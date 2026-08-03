"""End-to-end check of PO-vs-GRN 2-way matching's definition of done.

Like the other verify scripts, this runs against the real DataHub instance and
the real Supabase database. No Vertex AI — there is no model in this path at all
(agent_specifications.md §9). Run from the backend directory::

    python -m app.scripts.verify_po_matching

What it proves (agent_specifications.md §9, "Definition of done"):

  Scenario 1: A PO for three SKUs, finalized. A linked GRN receives SKU A at the
  ordered quantity (matched, closes the line), SKU B at *less* than ordered (a
  normal partial delivery — matched, not a variance, per the fix that replaced
  an equality check with an outstanding-quantity check), SKU D at *more* than
  ordered (a genuine over-receipt — quantity_variance), and SKU C, never on the
  PO at all (receiving_exception). In Postgres: A, B and D each get an
  Inventory + PutawayTask row; C gets neither. All four carry the right
  match_status, and the PO items' accumulated quantity_received is correct.

  Scenario 2 (DataHub, read back off the real server): B carries
  `po-quantity-variance` and C carries `po-receiving-exception` — and both still
  carry the demand tag and the owner that were on their SKU entity beforehand.
  This is the Log-6 clobbering bug checked on a second write path: the test suite
  proves the merge against a fake client, but "an upsert really does replace the
  whole aspect server-side" is an assumption about GMS, not about our code, so it
  is worth one live confirmation. To make that meaningful the script seeds a
  demand tag + Trend Analyst owner onto B and C first, then re-reads after.

  Scenario 3: the PO item -> GRN item lineage edge exists with a **non-zero**
  auditStamp.time. `client.lineage.add_lineage()` always writes time=0 and this
  project has had to fix that twice (Log-5, Log-6); reading the stamp back off
  the server is what stops a third.

  Scenario 4: PO status reflects partial receipt. Scenario 1 leaves SKU B short,
  so the PO must read `partially_received`, not `closed`.
"""

from __future__ import annotations

import asyncio
import sys
import uuid

from httpx import ASGITransport, AsyncClient

from app.agents.datahub_client import (
    ACTOR_PROCUREMENT,
    ACTOR_TREND_ANALYST,
    ENV,
    OWNERSHIP_TYPE_AI_AGENT,
    SKU_PLATFORM,
    build_client,
    grn_item_dataset_urn,
    purchase_order_item_dataset_urn,
    sku_dataset_urn,
)
from app.config import settings

# Same convention as the other verify scripts — the GMS URL the SDK talks to is
# not the URL a human opens, so printed links are built from the UI's.
DATAHUB_UI = "http://localhost:9002"

SEEDED_DEMAND_TAG = "trending-up"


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


def read_lineage_stamp(dh_client, grn_item_guid: str) -> tuple[str | None, int | None]:
    """Return (upstream urn, auditStamp.time) on a GRN line entity, off the server."""
    from datahub.metadata.schema_classes import UpstreamLineageClass

    urn = str(grn_item_dataset_urn(grn_item_guid))
    aspect = dh_client._graph.get_aspect(
        entity_urn=urn, aspect_type=UpstreamLineageClass
    )
    if aspect is None or not aspect.upstreams:
        return None, None
    upstream = aspect.upstreams[0]
    stamp = getattr(upstream, "auditStamp", None)
    return str(upstream.dataset), (getattr(stamp, "time", None) if stamp else None)


async def main() -> int:
    from sqlalchemy import select

    from app.database import AsyncSessionLocal
    from app.main import create_app
    from app.models.app_nwms_grn_item_model import GrnItem
    from app.models.app_nwms_inventory_model import Inventory
    from app.models.app_nwms_product_model import Product
    from app.models.app_nwms_purchase_order_item_model import PurchaseOrderItem
    from app.models.app_nwms_purchase_order_model import PurchaseOrder
    from app.models.app_nwms_putaway_task_model import PutawayTask

    print("Ant WMS — PO/GRN 2-way matching, end-to-end verification")
    print(f"DataHub:  {settings.datahub_gms_url}")
    print("Model:    none — this path is deterministic arithmetic (§9)")

    dh_client = build_client()
    dh_client.test_connection()
    print("DataHub connection OK")

    passed = True
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://verify", timeout=60.0
    ) as client:

        # ==================================================================
        # SETUP
        # ==================================================================
        rule("SETUP — tenant, warehouse, supplier, three products")

        setup = await client.post("/auth/setup-test-tenant", timeout=30.0)
        setup.raise_for_status()
        setup_data = setup.json()
        headers = {"Authorization": f"Bearer {setup_data['access_token']}"}
        tenant_guid = setup_data["tenant"]["guid"]
        print(f"  Tenant: {tenant_guid}")

        wh = await client.post(
            "/api/nwms/warehouses",
            json={"name": "Verify PO WH", "address": "1 Verify Way"},
            headers=headers,
        )
        wh.raise_for_status()
        wh_guid = wh.json()["guid"]
        print(f"  Warehouse: {wh_guid}")

        supplier = await client.post(
            "/api/nwms/entities",
            json={"entity_type": "SUPPLIER", "name": "Verify Supplies Ltd"},
            headers=headers,
        )
        supplier.raise_for_status()
        supplier_guid = supplier.json()["guid"]
        print(f"  Supplier: {supplier_guid}")

        run_tag = uuid.uuid4().hex[:8]
        skus = {
            "A": f"VPO-A-{run_tag}",
            "B": f"VPO-B-{run_tag}",
            "C": f"VPO-C-{run_tag}",
            "D": f"VPO-D-{run_tag}",
        }
        product_guids: dict[str, str] = {}
        async with AsyncSessionLocal() as session:
            for key, sku in skus.items():
                product = Product(
                    tenant_guid=uuid.UUID(tenant_guid),
                    sku=sku,
                    name=f"Verify Widget {key}",
                )
                session.add(product)
                await session.commit()
                await session.refresh(product)
                product_guids[key] = str(product.guid)
        print(f"  Products: {', '.join(skus.values())}")

        # Seed B, C and D so the merge check has something to preserve.
        for key in ("B", "C", "D"):
            seed_sku_entity(dh_client, tenant_guid, skus[key], f"Verify Widget {key}")
        print(f"  Seeded '{SEEDED_DEMAND_TAG}' + Trend Analyst owner onto B, C and D")

        # ==================================================================
        # SCENARIO 1 — PO for two SKUs, GRN with three lines
        # ==================================================================
        rule("SCENARIO 1 — four match outcomes from one finalize")

        po = await client.post(
            "/api/nwms/purchase-orders",
            json={"supplier_entity_guid": supplier_guid, "warehouse_guid": wh_guid},
            headers=headers,
        )
        po.raise_for_status()
        po_guid = po.json()["guid"]
        print(f"  PO {po.json()['po_number']} ({po_guid})")

        for key, quantity in (("A", 100), ("B", 50), ("D", 20)):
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
        finalized_po = await client.post(
            f"/api/nwms/purchase-orders/{po_guid}/finalize", headers=headers
        )
        finalized_po.raise_for_status()
        print("  PO finalized (ordered A=100, B=50, D=20)")

        grn = await client.post(
            "/api/nwms/grns",
            json={"warehouse_guid": wh_guid, "po_guid": po_guid},
            headers=headers,
        )
        grn.raise_for_status()
        grn_guid = grn.json()["guid"]

        # A closes exactly. B is a normal partial delivery (30 of 50) — matched,
        # not a variance. C was never ordered — a receiving exception. D is
        # over-received (25 of 20 ordered) — a genuine variance.
        for key, quantity in (("A", 100), ("B", 30), ("C", 10), ("D", 25)):
            line = await client.post(
                "/api/nwms/grn-items",
                json={
                    "grn_guid": grn_guid,
                    "product_guid": product_guids[key],
                    "quantity_received": quantity,
                },
                headers=headers,
            )
            line.raise_for_status()
        print(f"  GRN {grn.json()['grn_number']} (received A=100, B=30, C=10, D=25)")

        finalized = await client.post(
            f"/api/nwms/grns/{grn_guid}/finalize", headers=headers
        )
        finalized.raise_for_status()
        print("  GRN finalized — match ran")

        # -- Postgres assertions -------------------------------------------
        rule("SCENARIO 1 — Postgres")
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
                statuses.get("B") == "matched",
                "SKU B -> matched (partial delivery, not a variance)",
                str(statuses.get("B")),
            )
            passed &= ok(
                statuses.get("C") == "receiving_exception",
                "SKU C -> receiving_exception",
                str(statuses.get("C")),
            )
            passed &= ok(
                statuses.get("D") == "quantity_variance",
                "SKU D -> quantity_variance (over-received)",
                str(statuses.get("D")),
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
            passed &= ok(product_guids["B"] in stocked, "SKU B has an Inventory row")
            passed &= ok(product_guids["D"] in stocked, "SKU D has an Inventory row")
            passed &= ok(
                product_guids["C"] not in stocked,
                "SKU C has NO Inventory row",
                "held for human resolution",
            )
            passed &= ok(product_guids["A"] in tasked, "SKU A has a PutawayTask")
            passed &= ok(product_guids["B"] in tasked, "SKU B has a PutawayTask")
            passed &= ok(product_guids["D"] in tasked, "SKU D has a PutawayTask")
            passed &= ok(product_guids["C"] not in tasked, "SKU C has NO PutawayTask")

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
                received.get(product_guids["B"]) == 30,
                "PO line B accumulated 30",
                str(received.get(product_guids["B"])),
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
        # SCENARIO 4 — PO status reflects partial receipt
        # ==================================================================
        rule("SCENARIO 4 — PO status")
        async with AsyncSessionLocal() as session:
            row = await session.execute(
                select(PurchaseOrder).where(PurchaseOrder.guid == uuid.UUID(po_guid))
            )
            po_row = row.scalar_one()
            passed &= ok(
                po_row.status == "partially_received",
                "PO status is partially_received",
                f"B is 30/50 short — {po_row.status}",
            )

        # ==================================================================
        # SCENARIO 2 — tags on the real server, with existing metadata intact
        # ==================================================================
        rule("SCENARIO 2 — DataHub tags (read back off the server)")

        for clean_key in ("A", "B"):
            clean_tags, _ = read_sku_state(dh_client, tenant_guid, skus[clean_key])
            passed &= ok(
                "po-quantity-variance" not in clean_tags
                and "po-receiving-exception" not in clean_tags,
                f"SKU {clean_key} carries no match tag",
                "a clean match (full or partial) is not flagged",
            )

        for key, expected_tag in (
            ("D", "po-quantity-variance"),
            ("C", "po-receiving-exception"),
        ):
            tags, owners = read_sku_state(dh_client, tenant_guid, skus[key])
            passed &= ok(
                expected_tag in tags, f"SKU {key} carries {expected_tag}", ", ".join(sorted(tags))
            )
            # The Log-6 clobbering guard, live.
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

        # ==================================================================
        # SCENARIO 3 — lineage edge with a non-zero audit stamp
        # ==================================================================
        rule("SCENARIO 3 — DataHub lineage (read back off the server)")

        for key in ("A", "B", "D"):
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
            print(f"        {DATAHUB_UI}/dataset/{grn_item_dataset_urn(grn_item_guids[key])}")

        upstream_c, _ = read_lineage_stamp(dh_client, grn_item_guids["C"])
        passed &= ok(
            upstream_c is None,
            "SKU C has no lineage edge",
            "no PO line for an exception to be downstream of",
        )

    rule("RESULT")
    print("  ALL CHECKS PASSED" if passed else "  SOME CHECKS FAILED — see above")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
