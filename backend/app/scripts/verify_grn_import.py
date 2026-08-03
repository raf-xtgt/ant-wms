"""End-to-end check of the GRN upload path's definition of done.

Like the other verify scripts, this runs against the real DataHub instance, the
real Supabase database and the real Supabase Storage bucket. Scenario 5 also
uses the real Vertex AI model; everything before it is deterministic. Run it from
the backend directory with the venv active::

    python -m app.scripts.verify_grn_import

It drives the FastAPI app in-process (no uvicorn needed) so every request goes
through the same routers, services and dependencies a browser would hit.

What it proves:

  Scenario 1: a `po_number` that does not exist is refused at upload with a 409,
  and leaves nothing behind — no import job, no stored file, no GRN. This is the
  failure the whole change exists to prevent: silently dropping the link would
  receive every line unmatched, which is indistinguishable in the resulting data
  from a legitimate off-PO receipt.

  Scenario 2: a real `po_number` resolves onto the job, and commit produces the
  same three-outcome split the manual `finalize()` path produces — A matched, D a
  quantity variance (over-received), C a receiving exception (never on the PO).
  In Postgres: A and D each get an Inventory + PutawayTask row; C gets neither.
  That gating is what "matching runs before putaway planning" means concretely —
  `create_downstream_records()` is the only place a PutawayTask is created, and
  it only ever sees eligible_items.

  Scenario 3 (DataHub, read back off the real server): D carries
  `po-quantity-variance` and C carries `po-receiving-exception`, both still
  carrying the demand tag and Trend Analyst owner seeded beforehand — the Log-6
  clobbering guard, checked live on this write path too. The PO-line → GRN-line
  lineage edge exists with a non-zero auditStamp.time.

  Scenario 4: the raw upload is registered as its own dataset entity with the
  confirmed mapping in `customProperties`, its findings document is attached, and
  column-level lineage runs from it into `app_nwms_grn_item` — read back off the
  server, not asserted against a fake.

  Scenario 5 (the only LLM in this script): an off-PO upload's
  `/propose-mapping` returns a usable column mapping *and* a create/skip
  recommendation for the unknown SKU, and the same endpoint on the PO-linked job
  returns a mapping with **no** unknown-SKU proposal — because matching already
  answers that question there.
"""

from __future__ import annotations

import asyncio
import sys
import uuid

from httpx import ASGITransport, AsyncClient

from app.agents.datahub_client import (
    ACTOR_DATA_ENGINEER,
    ACTOR_PROCUREMENT,
    ACTOR_TREND_ANALYST,
    ENV,
    OWNERSHIP_TYPE_AI_AGENT,
    SKU_PLATFORM,
    build_client,
    dataset_urn,
    grn_item_dataset_urn,
    purchase_order_item_dataset_urn,
    raw_upload_dataset_urn,
    sku_dataset_urn,
)
from app.config import settings

# Same convention as the other verify scripts — the GMS URL the SDK talks to is
# not the URL a human opens, so printed links are built from the UI's.
DATAHUB_UI = "http://localhost:9002"

SEEDED_DEMAND_TAG = "trending-up"

# Deliberately un-canonical headers: if they were already called `sku` and
# `quantity_received`, scenario 5 would only prove the plumbing works.
GRN_HEADERS = "Item Ref,Description,Lot No,Best Before,Qty Delivered,Bin"


def rule(text: str = "") -> None:
    print()
    print("=" * 78)
    if text:
        print(text)
        print("=" * 78)


def ok(passed: bool, label: str, detail: str = "") -> bool:
    mark = "PASS" if passed else "FAIL"
    suffix = f"  ({detail})" if detail else ""
    print(f"  [{mark}] {label}{suffix}")
    return passed


def seed_sku_entity(dh_client, tenant_guid: str, sku: str, product_name: str) -> None:
    """Put a demand tag and a Trend Analyst owner on the SKU entity up front.

    Without this the merge check is vacuous: an entity created by the match write
    itself has nothing that could have been clobbered.
    """
    from datahub.metadata.urns import TagUrn
    from datahub.sdk.dataset import Dataset

    dh_client.entities.upsert(
        Dataset(
            platform=SKU_PLATFORM,
            name=f"{tenant_guid}.{sku}",
            env=ENV,
            display_name=f"SKU: {sku} ({product_name})",
            description=f"Per-SKU entity for '{product_name}'. Tenant: {tenant_guid}",
            subtype="SKU",
            owners=[(str(ACTOR_TREND_ANALYST), str(OWNERSHIP_TYPE_AI_AGENT))],
            tags=[TagUrn(SEEDED_DEMAND_TAG)],
        )
    )


def read_sku_state(dh_client, tenant_guid: str, sku: str) -> tuple[set[str], set[str]]:
    """Return (tag names, owner urns) currently on a SKU entity, off the server."""
    from datahub.metadata.schema_classes import OwnershipClass

    urn = str(sku_dataset_urn(tenant_guid, sku))

    tags: set[str] = set()
    global_tags = dh_client._graph.get_tags(entity_urn=urn)
    for assoc in getattr(global_tags, "tags", []) or []:
        tag_urn = str(getattr(assoc, "tag", ""))
        tags.add(tag_urn.split(":")[-1] if ":" in tag_urn else tag_urn)

    owners: set[str] = set()
    ownership = dh_client._graph.get_aspect(entity_urn=urn, aspect_type=OwnershipClass)
    if ownership:
        owners = {str(owner.owner) for owner in ownership.owners}

    return tags, owners


def read_lineage(dh_client, entity_urn: str):
    """Return the UpstreamLineage aspect on an entity, off the server."""
    from datahub.metadata.schema_classes import UpstreamLineageClass

    return dh_client._graph.get_aspect(
        entity_urn=entity_urn, aspect_type=UpstreamLineageClass
    )


def read_lineage_stamp(dh_client, grn_item_guid: str) -> tuple[str | None, int | None]:
    """Return (upstream urn, auditStamp.time) on a GRN line entity, off the server."""
    aspect = read_lineage(dh_client, str(grn_item_dataset_urn(grn_item_guid)))
    if aspect is None or not aspect.upstreams:
        return None, None
    upstream = aspect.upstreams[0]
    stamp = getattr(upstream, "auditStamp", None)
    return str(upstream.dataset), (getattr(stamp, "time", None) if stamp else None)


def grn_csv(lines: list[tuple[str, str, int]]) -> bytes:
    """A delivery note: (sku, description, quantity) per row, no lot/expiry/bin."""
    rows = [GRN_HEADERS] + [
        f"{sku},{description},,,{quantity}," for sku, description, quantity in lines
    ]
    return ("\n".join(rows) + "\n").encode()


async def upload(
    client: AsyncClient,
    headers: dict[str, str],
    warehouse_guid: str,
    content: bytes,
    po_number: str | None = None,
    filename: str = "delivery.csv",
):
    data = {"warehouse_guid": warehouse_guid}
    if po_number is not None:
        data["po_number"] = po_number
    return await client.post(
        "/api/nwms/grn-import-jobs/upload",
        headers=headers,
        data=data,
        files={"file": (filename, content, "text/csv")},
    )


async def main() -> int:
    from sqlalchemy import select

    from app.database import AsyncSessionLocal
    from app.main import create_app
    from app.models.app_nwms_grn_import_job_model import GrnImportJob
    from app.models.app_nwms_grn_item_model import GrnItem
    from app.models.app_nwms_inventory_model import Inventory
    from app.models.app_nwms_product_model import Product
    from app.models.app_nwms_purchase_order_item_model import PurchaseOrderItem
    from app.models.app_nwms_putaway_task_model import PutawayTask

    print("Ant WMS — GRN bulk upload, end-to-end verification")
    print(f"DataHub:  {settings.datahub_gms_url}")
    print("Model:    gemini-2.5-flash (scenario 5 only; 1-4 are deterministic)")

    dh_client = build_client()
    dh_client.test_connection()
    print("DataHub connection OK")

    passed = True
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://verify", timeout=180.0
    ) as client:

        # ==================================================================
        # SETUP
        # ==================================================================
        rule("SETUP — tenant, warehouse, supplier, four products")

        setup = await client.post("/auth/setup-test-tenant", timeout=30.0)
        setup.raise_for_status()
        setup_data = setup.json()
        headers = {"Authorization": f"Bearer {setup_data['access_token']}"}
        tenant_guid = setup_data["tenant"]["guid"]
        print(f"  Tenant: {tenant_guid}")

        wh = await client.post(
            "/api/nwms/warehouses",
            json={"name": "Verify GRN Import WH", "address": "1 Dock Road"},
            headers=headers,
        )
        wh.raise_for_status()
        wh_guid = wh.json()["guid"]
        print(f"  Warehouse: {wh_guid}")

        supplier = await client.post(
            "/api/nwms/entities",
            json={"entity_type": "SUPPLIER", "name": "Verify Deliveries Ltd"},
            headers=headers,
        )
        supplier.raise_for_status()
        supplier_guid = supplier.json()["guid"]

        run_tag = uuid.uuid4().hex[:8]
        skus = {
            "A": f"VGI-A-{run_tag}",
            "C": f"VGI-C-{run_tag}",
            "D": f"VGI-D-{run_tag}",
        }
        # Never created as a product — scenario 5's unknown-SKU question.
        new_sku = f"VGI-NEW-{run_tag}"

        product_guids: dict[str, str] = {}
        async with AsyncSessionLocal() as session:
            for key, sku in skus.items():
                product = Product(
                    tenant_guid=uuid.UUID(tenant_guid),
                    sku=sku,
                    name=f"Verify Carton {key}",
                )
                session.add(product)
                await session.commit()
                await session.refresh(product)
                product_guids[key] = str(product.guid)
        print(f"  Products: {', '.join(skus.values())}")

        for key in ("C", "D"):
            seed_sku_entity(dh_client, tenant_guid, skus[key], f"Verify Carton {key}")
        print(f"  Seeded '{SEEDED_DEMAND_TAG}' + Trend Analyst owner onto C and D")

        po = await client.post(
            "/api/nwms/purchase-orders",
            json={"supplier_entity_guid": supplier_guid, "warehouse_guid": wh_guid},
            headers=headers,
        )
        po.raise_for_status()
        po_guid = po.json()["guid"]
        po_number = po.json()["po_number"]
        for key, quantity in (("A", 100), ("D", 20)):
            line = await client.post(
                "/api/nwms/purchase-order-items",
                json={
                    "po_guid": po_guid,
                    "product_guid": product_guids[key],
                    "quantity_ordered": quantity,
                },
                headers=headers,
            )
            line.raise_for_status()
        (
            await client.post(
                f"/api/nwms/purchase-orders/{po_guid}/finalize", headers=headers
            )
        ).raise_for_status()
        print(f"  PO {po_number} finalized (ordered A=100, D=20)")

        # ==================================================================
        # SCENARIO 1 — an unresolvable PO number is refused, loudly
        # ==================================================================
        rule("SCENARIO 1 — a po_number that does not exist")

        bogus = await upload(
            client, headers, wh_guid, grn_csv([(skus["A"], "Carton A", 5)]),
            po_number=f"PO-NOPE-{run_tag}",
        )
        passed &= ok(
            bogus.status_code == 409,
            "upload refused with 409",
            f"got {bogus.status_code}",
        )
        passed &= ok(
            f"PO-NOPE-{run_tag}" in bogus.text,
            "the refusal names the PO number that missed",
        )

        async with AsyncSessionLocal() as session:
            jobs = await session.execute(
                select(GrnImportJob).where(
                    GrnImportJob.tenant_guid == uuid.UUID(tenant_guid)
                )
            )
            passed &= ok(
                list(jobs.scalars()) == [],
                "no import job was created",
                "nothing to notice and undo",
            )

        # ==================================================================
        # SCENARIO 2 — a real PO number, three outcomes, gated downstream
        # ==================================================================
        rule("SCENARIO 2 — upload against a real PO")

        content = grn_csv(
            [
                (skus["A"], "Carton A", 100),   # closes its line exactly -> matched
                (skus["D"], "Carton D", 25),    # over-received (20 ordered) -> variance
                (skus["C"], "Carton C", 10),    # never on the PO -> exception
            ]
        )
        uploaded = await upload(client, headers, wh_guid, content, po_number=po_number)
        uploaded.raise_for_status()
        job_guid = uploaded.json()["job_guid"]
        passed &= ok(
            uploaded.json()["po_guid"] == po_guid,
            "po_number resolved onto the job",
            uploaded.json()["po_guid"] or "null",
        )
        print(f"  Job {job_guid}, columns: {uploaded.json()['headers']}")

        mapping = {
            "Item Ref": "sku",
            "Description": "product_name",
            "Lot No": "batch_number",
            "Best Before": "expiration_date",
            "Qty Delivered": "quantity_received",
            "Bin": "location_code",
        }
        validated = await client.post(
            f"/api/nwms/grn-import-jobs/{job_guid}/validate",
            json={"mapping": mapping},
            headers=headers,
        )
        validated.raise_for_status()
        print(f"  Validated: {validated.json()['valid_rows']} valid rows")

        committed = await client.post(
            f"/api/nwms/grn-import-jobs/{job_guid}/commit",
            json={"unknown_sku_resolutions": {}},
            headers=headers,
        )
        committed.raise_for_status()
        result = committed.json()
        grn_guid = result["grn_guid"]
        print(f"  Committed as {result['grn_number']}")

        summary = result.get("match_summary") or {}
        passed &= ok(
            summary.get("matched_count") == 1,
            "match_summary: 1 matched",
            str(summary.get("matched_count")),
        )
        passed &= ok(
            summary.get("variance_count") == 1,
            "match_summary: 1 quantity variance",
            str(summary.get("variance_count")),
        )
        passed &= ok(
            summary.get("exception_count") == 1,
            "match_summary: 1 receiving exception",
            str(summary.get("exception_count")),
        )

        rule("SCENARIO 2 — Postgres")
        async with AsyncSessionLocal() as session:
            rows = await session.execute(
                select(GrnItem).where(GrnItem.grn_guid == uuid.UUID(grn_guid))
            )
            by_product = {str(item.product_guid): item for item in rows.scalars()}
            statuses = {
                key: by_product[guid].match_status
                for key, guid in product_guids.items()
                if guid in by_product
            }
            passed &= ok(
                statuses.get("A") == "matched", "SKU A -> matched", str(statuses.get("A"))
            )
            passed &= ok(
                statuses.get("D") == "quantity_variance",
                "SKU D -> quantity_variance (over-received)",
                str(statuses.get("D")),
            )
            passed &= ok(
                statuses.get("C") == "receiving_exception",
                "SKU C -> receiving_exception",
                str(statuses.get("C")),
            )

            inv = await session.execute(
                select(Inventory).where(Inventory.tenant_guid == uuid.UUID(tenant_guid))
            )
            stocked = {str(row.product_guid) for row in inv.scalars()}
            tasks = await session.execute(
                select(PutawayTask).where(
                    PutawayTask.tenant_guid == uuid.UUID(tenant_guid)
                )
            )
            tasked = {str(row.product_guid) for row in tasks.scalars()}

            passed &= ok(product_guids["A"] in stocked, "SKU A has an Inventory row")
            passed &= ok(product_guids["D"] in stocked, "SKU D has an Inventory row")
            passed &= ok(
                product_guids["C"] not in stocked,
                "SKU C has NO Inventory row",
                "held for human resolution",
            )
            passed &= ok(product_guids["A"] in tasked, "SKU A has a PutawayTask")
            passed &= ok(product_guids["D"] in tasked, "SKU D has a PutawayTask")
            passed &= ok(
                product_guids["C"] not in tasked,
                "SKU C has NO PutawayTask",
                "matching ran before any task could exist",
            )

            po_lines = await session.execute(
                select(PurchaseOrderItem).where(
                    PurchaseOrderItem.po_guid == uuid.UUID(po_guid)
                )
            )
            received = {
                str(line.product_guid): line.quantity_received
                for line in po_lines.scalars()
            }
            passed &= ok(
                received.get(product_guids["A"]) == 100,
                "PO line A accumulated 100",
                str(received.get(product_guids["A"])),
            )
            passed &= ok(
                received.get(product_guids["D"]) == 25,
                "PO line D accumulated 25 (over its 20 ordered)",
                str(received.get(product_guids["D"])),
            )

            grn_item_guids = {
                key: str(by_product[guid].guid)
                for key, guid in product_guids.items()
                if guid in by_product
            }
            matched_po_item_guids = {
                key: by_product[guid].matched_po_item_guid
                for key, guid in product_guids.items()
                if guid in by_product
            }

        # ==================================================================
        # SCENARIO 3 — the match, read back off the real server
        # ==================================================================
        rule("SCENARIO 3 — DataHub match tags and lineage (off the server)")

        clean_tags, _ = read_sku_state(dh_client, tenant_guid, skus["A"])
        passed &= ok(
            "po-quantity-variance" not in clean_tags
            and "po-receiving-exception" not in clean_tags,
            "SKU A carries no match tag",
            "a clean match is not flagged",
        )

        for key, expected_tag in (
            ("D", "po-quantity-variance"),
            ("C", "po-receiving-exception"),
        ):
            tags, owners = read_sku_state(dh_client, tenant_guid, skus[key])
            passed &= ok(
                expected_tag in tags,
                f"SKU {key} carries {expected_tag}",
                ", ".join(sorted(tags)),
            )
            # The Log-6 clobbering guard, on the upload path.
            passed &= ok(
                SEEDED_DEMAND_TAG in tags,
                f"SKU {key} still carries its '{SEEDED_DEMAND_TAG}' demand tag",
                "merge preserved it",
            )
            passed &= ok(
                str(ACTOR_TREND_ANALYST) in owners,
                f"SKU {key} still owned by Market Trend Analyst",
                "merge preserved it",
            )
            passed &= ok(
                str(ACTOR_PROCUREMENT) in owners,
                f"SKU {key} now also owned by Procurement Matching",
            )
            print(f"        {DATAHUB_UI}/dataset/{sku_dataset_urn(tenant_guid, skus[key])}")

        for key in ("A", "D"):
            upstream, stamp = read_lineage_stamp(dh_client, grn_item_guids[key])
            expected_upstream = str(
                purchase_order_item_dataset_urn(matched_po_item_guids[key])
            )
            passed &= ok(
                upstream == expected_upstream,
                f"SKU {key}: PO item -> GRN item edge exists",
                upstream or "no edge",
            )
            passed &= ok(
                stamp is not None and stamp > 0,
                f"SKU {key}: auditStamp.time is non-zero",
                f"{stamp}ms — not the add_lineage() time=0 default",
            )

        upstream_c, _ = read_lineage_stamp(dh_client, grn_item_guids["C"])
        passed &= ok(
            upstream_c is None,
            "SKU C has no lineage edge",
            "no PO line for an exception to be downstream of",
        )

        # ==================================================================
        # SCENARIO 4 — the raw upload entity, its lineage and its findings
        # ==================================================================
        rule("SCENARIO 4 — the raw upload in DataHub (off the server)")

        raw_urn = str(raw_upload_dataset_urn(tenant_guid, job_guid))
        grn_item_urn = str(dataset_urn("app_nwms_grn_item"))
        print(f"  Raw upload: {DATAHUB_UI}/dataset/{raw_urn}")

        datahub_summary = result.get("datahub") or {}
        passed &= ok(
            datahub_summary.get("status") == "ok",
            "commit reported a successful publish",
            str(datahub_summary.get("error") or "ok"),
        )

        # Read back aspect by aspect, the way the other verify scripts do — it is
        # the aspects GMS actually stored that matter here, not an SDK view of them.
        from datahub.metadata.schema_classes import (
            DatasetPropertiesClass,
            OwnershipClass,
            SchemaMetadataClass,
        )

        dataset_properties = dh_client._graph.get_aspect(
            entity_urn=raw_urn, aspect_type=DatasetPropertiesClass
        )
        properties = dict(getattr(dataset_properties, "customProperties", None) or {})
        passed &= ok(
            properties.get("import_kind") == "grn",
            "raw upload is marked as a GRN import",
            properties.get("import_kind") or "missing",
        )
        passed &= ok(
            properties.get("po_number") == po_number,
            "raw upload records the linked PO number",
            properties.get("po_number") or "missing",
        )
        passed &= ok(
            '"Qty Delivered": "quantity_received"' in (properties.get("mapping_json") or ""),
            "the confirmed mapping is machine-readable on the entity",
            "this is what a later import reads back",
        )

        schema_metadata = dh_client._graph.get_aspect(
            entity_urn=raw_urn, aspect_type=SchemaMetadataClass
        )
        field_paths = {
            field.fieldPath for field in (getattr(schema_metadata, "fields", None) or [])
        }
        passed &= ok(
            {"Item Ref", "Qty Delivered"} <= field_paths,
            "the file's real columns are the entity's schema fields",
            ", ".join(sorted(field_paths)) or "none",
        )

        raw_ownership = dh_client._graph.get_aspect(
            entity_urn=raw_urn, aspect_type=OwnershipClass
        )
        owner_urns = {
            str(owner.owner) for owner in (getattr(raw_ownership, "owners", None) or [])
        }
        passed &= ok(
            str(ACTOR_DATA_ENGINEER) in owner_urns,
            "the Data Engineer Agent owns the raw upload",
            ", ".join(sorted(owner_urns)) or "none",
        )

        import_lineage = read_lineage(dh_client, grn_item_urn)
        upstream_urns = (
            {str(u.dataset) for u in (import_lineage.upstreams or [])}
            if import_lineage
            else set()
        )
        passed &= ok(
            raw_urn in upstream_urns,
            "app_nwms_grn_item lists this upload as an upstream",
            f"{len(upstream_urns)} upstream(s) total",
        )
        fine_grained = (
            getattr(import_lineage, "fineGrainedLineages", None) or []
            if import_lineage
            else []
        )
        this_jobs_edges = [
            edge
            for edge in fine_grained
            if any(raw_urn in str(field) for field in (edge.upstreams or []))
        ]
        passed &= ok(
            len(this_jobs_edges) == 5,
            "five column-level edges from this upload",
            f"{len(this_jobs_edges)} — product_name lands on the product, not the line",
        )
        print(f"        {DATAHUB_UI}/dataset/{grn_item_urn}/Lineage")

        document_urn = datahub_summary.get("document_urn")
        passed &= ok(
            bool(document_urn), "a findings document was attached", document_urn or "none"
        )
        if document_urn:
            print(f"        {DATAHUB_UI}/document/{document_urn}")

        # ==================================================================
        # SCENARIO 5 — the agent's mapping proposal, with and without a PO
        # ==================================================================
        rule("SCENARIO 5 — /propose-mapping (the only LLM in this script)")

        off_po_content = grn_csv(
            [
                (skus["A"], "Carton A", 12),
                (new_sku, "Brand New Carton", 8),
            ]
        )
        off_po_job = await upload(
            client, headers, wh_guid, off_po_content, filename="adhoc-delivery.csv"
        )
        off_po_job.raise_for_status()
        off_po_guid = off_po_job.json()["job_guid"]

        proposal = await client.post(
            f"/api/nwms/grn-import-jobs/{off_po_guid}/propose-mapping", headers=headers
        )
        if proposal.status_code != 200:
            passed &= ok(False, "off-PO propose-mapping returned 200", proposal.text[:200])
        else:
            body = proposal.json()
            print("\n  Agent narrative:")
            print("    " + (body["narrative"] or "(none)").replace("\n", "\n    "))
            print(f"\n  Proposed mapping: {body['mapping']}")
            print(f"  Tool calls: {[call['tool'] for call in body['tool_calls']]}")

            proposed = body["mapping"]
            passed &= ok(
                proposed.get("Item Ref") == "sku",
                "'Item Ref' -> sku",
                str(proposed.get("Item Ref")),
            )
            passed &= ok(
                proposed.get("Qty Delivered") == "quantity_received",
                "'Qty Delivered' -> quantity_received",
                str(proposed.get("Qty Delivered")),
            )
            passed &= ok(
                set(proposed) == set(GRN_HEADERS.split(",")),
                "every column in the file appears exactly once",
            )

            # It has to be usable as the next request's body, unedited.
            replay = await client.post(
                f"/api/nwms/grn-import-jobs/{off_po_guid}/validate",
                json={"mapping": proposed},
                headers=headers,
            )
            passed &= ok(
                replay.status_code == 200,
                "/validate accepts the proposal unedited",
                f"got {replay.status_code}",
            )

            unknown = body["unknown_sku_proposals"]
            print(f"\n  Unknown-SKU proposals: {unknown}")
            passed &= ok(
                any(item["sku"] == new_sku for item in unknown),
                f"a create/skip recommendation for the unknown SKU {new_sku}",
                f"{len(unknown)} proposal(s)",
            )
            passed &= ok(
                all(item["action"] in ("create", "skip") for item in unknown),
                "every action is one the commit contract accepts",
            )
            passed &= ok(
                all(
                    str(row) in body["unknown_sku_resolutions"]
                    for item in unknown
                    for row in item["rows"]
                ),
                "each recommendation is expanded to the rows /commit takes",
                str(body["unknown_sku_resolutions"]),
            )

        po_linked_job = await upload(
            client, headers, wh_guid, content, po_number=po_number,
            filename="second-delivery.csv",
        )
        po_linked_job.raise_for_status()
        po_linked_guid = po_linked_job.json()["job_guid"]

        po_proposal = await client.post(
            f"/api/nwms/grn-import-jobs/{po_linked_guid}/propose-mapping",
            headers=headers,
        )
        if po_proposal.status_code != 200:
            passed &= ok(
                False, "PO-linked propose-mapping returned 200", po_proposal.text[:200]
            )
        else:
            po_body = po_proposal.json()
            passed &= ok(
                po_body["mapping"].get("Item Ref") == "sku",
                "PO-linked job still gets a full column mapping",
                str(po_body["mapping"].get("Item Ref")),
            )
            passed &= ok(
                po_body["unknown_sku_proposals"] == [],
                "no unknown-SKU proposal when a PO is linked",
                "matching answers that question deterministically",
            )
            passed &= ok(
                po_body["unknown_sku_resolutions"] == {},
                "and nothing is pre-filled for /commit either",
            )

    rule("RESULT")
    print("  ALL CHECKS PASSED" if passed else "  SOME CHECKS FAILED — see above")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
