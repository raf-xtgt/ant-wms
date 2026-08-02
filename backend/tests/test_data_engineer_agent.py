"""The deterministic halves of the Data Engineer Agent.

Two things are under test here, and neither of them is the LLM:

* the data-quality checks, which are plain SQL and Python (§2 step 6);
* the DataHub writes that follow a confirmed mapping (§2 step 8), exercised
  against a recording fake client rather than a live instance.

The reasoning step is verified separately, end to end, against the real DataHub
and Vertex AI — see `scripts/verify_data_engineer_agent.py`. Putting a live LLM
call in this suite would make it slow, costly and non-deterministic for no gain.
"""

import json
import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.data_engineer.propose_mapping import (
    ProposalParseError,
    build_prompt,
    parse_proposal,
)
from app.agents.datahub_client import (
    import_transform_job_urn,
    raw_upload_dataset_urn,
)
from app.models.app_nwms_data_import_job_model import DataImportJob
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.services.storage_service import StorageService
from tests.fake_datahub import ExplodingDataHubClient

HEADERS = ["SKU", "Product Name", "Cat", "Unit Cost ($)", "Reorder Pt", "Qty On Hnd", "Bin"]

CSV_WITH_LOCATIONS = b"""SKU,Product Name,Cat,Unit Cost ($),Reorder Pt,Qty On Hnd,Bin
LOC-1,Located Widget,tools,5.00,3,40,A-01-01-01
LOC-2,Unlocated Widget,tools,6.00,3,25,Z-99-99-99
LOC-3,No Bin Widget,tools,7.00,3,10,
"""

MAPPING_WITH_LOCATION = {
    "SKU": "sku",
    "Product Name": "name",
    "Cat": "category",
    "Unit Cost ($)": "unit_cost",
    "Reorder Pt": "reorder_point",
    "Qty On Hnd": "quantity_on_hand",
    "Bin": "location_code",
}


@pytest.fixture
def fake_storage(monkeypatch):
    store: dict[str, bytes] = {}

    async def upload(self, path, content, content_type="application/octet-stream"):
        store[path] = content
        return path

    async def download(self, path):
        return store[path]

    async def delete(self, path):
        store.pop(path, None)

    monkeypatch.setattr(StorageService, "upload", upload)
    monkeypatch.setattr(StorageService, "download", download)
    monkeypatch.setattr(StorageService, "delete", delete)
    return store


@pytest_asyncio.fixture
async def tenant_with_bin(client: AsyncClient, db_session: AsyncSession):
    """A tenant, a warehouse, and exactly one real bin: `A-01-01-01`.

    That single known code is what makes the referential check falsifiable — a row
    naming `Z-99-99-99` must be treated differently from one naming `A-01-01-01`.
    """
    response = await client.post("/auth/setup-test-tenant")
    assert response.status_code == 201
    payload = response.json()
    headers = {"Authorization": f"Bearer {payload['access_token']}"}

    warehouse = await client.post(
        "/api/nwms/warehouses", json={"name": "Agent Test WH"}, headers=headers
    )
    warehouse_guid = warehouse.json()["guid"]
    tenant_guid = uuid.UUID(payload["tenant"]["guid"])

    floor = await client.post(
        "/api/nwms/wh-floors",
        json={"floor_code": "F1", "wh_guid": warehouse_guid},
        headers=headers,
    )
    assert floor.status_code == 201
    floor_guid = uuid.UUID(floor.json()["guid"])

    node = WhLayoutNode(
        tenant_guid=tenant_guid,
        warehouse_guid=uuid.UUID(warehouse_guid),
        floor_guid=floor_guid,
        category="storage",
        type="rack",
        name="Rack A-01",
        x=0,
        y=0,
        w=1,
        h=1,
        row_code="A",
        aisle_code="01",
        running_number=1,
    )
    db_session.add(node)
    await db_session.flush()

    db_session.add(
        WhLayoutNodeLocation(
            tenant_guid=tenant_guid,
            layout_node_guid=node.guid,
            location_code="A-01-01-01",
            row_code="A",
            aisle_code="01",
            shelf_number=1,
            bin_number=1,
            qr_code_token=f"qr-{uuid.uuid4()}",
            status="active",
        )
    )
    await db_session.commit()

    return headers, warehouse_guid, tenant_guid


async def _upload(client, headers, warehouse_guid, name, content):
    response = await client.post(
        "/api/nwms/data-import-jobs/upload",
        headers=headers,
        data={"warehouse_guid": warehouse_guid},
        files={"file": (name, content, "text/csv")},
    )
    assert response.status_code == 201
    return response.json()["job_guid"]


# ---------------------------------------------------------------------------
# Parsing the agent's reply (no LLM involved)
# ---------------------------------------------------------------------------


def test_parse_proposal_reads_the_fenced_block():
    reply = """\
I checked the canonical schema and found a prior upload for this tenant.

```json
{
  "mappings": [
    {"raw_column": "SKU", "canonical_field": "sku", "confidence": 0.98, "rationale": "Canonical name."},
    {"raw_column": "Qty On Hnd", "canonical_field": "quantity_on_hand", "confidence": 0.91, "rationale": "Abbreviation."}
  ],
  "unmatched_columns": [{"raw_column": "Bin", "reason": "Ambiguous."}],
  "prior_mapping_note": "Reused raw_upload.t.j",
  "prior_raw_upload_urns": ["urn:li:dataset:(urn:li:dataPlatform:file,raw_upload.t.j,PROD)"],
  "overall_confidence": 0.94
}
```
"""
    proposal = parse_proposal(reply, ["SKU", "Qty On Hnd", "Bin"])

    assert [m.canonical_field for m in proposal.mappings] == ["sku", "quantity_on_hand"]
    assert [u.raw_column for u in proposal.unmatched_columns] == ["Bin"]
    assert proposal.prior_mapping_note == "Reused raw_upload.t.j"
    assert proposal.overall_confidence == pytest.approx(0.94)
    # The prose survives so the wizard can show the agent's reasoning.
    assert "prior upload" in proposal.narrative
    # And the result is directly usable as /validate's request body.
    assert proposal.as_mapping_json() == {
        "SKU": "sku",
        "Qty On Hnd": "quantity_on_hand",
        "Bin": None,
    }


def test_parse_proposal_rejects_what_the_file_does_not_contain():
    """A hallucinated column, an unknown canonical field, a doubly-claimed target
    and a forgotten column must never reach /validate, which would answer with a
    confusing 400 rather than pointing at the agent."""
    reply = """```json
{
  "mappings": [
    {"raw_column": "SKU", "canonical_field": "sku", "confidence": 0.9},
    {"raw_column": "Ghost Column", "canonical_field": "name", "confidence": 0.9},
    {"raw_column": "Product Name", "canonical_field": "warehouse_vibes", "confidence": 0.9},
    {"raw_column": "Cat", "canonical_field": "sku", "confidence": 0.5}
  ],
  "unmatched_columns": []
}
```"""
    proposal = parse_proposal(reply, ["SKU", "Product Name", "Cat", "Bin"])

    assert [(m.raw_column, m.canonical_field) for m in proposal.mappings] == [("SKU", "sku")]
    # Everything the parser refused, plus the column the agent never mentioned,
    # falls through to the human as unmatched.
    assert {u.raw_column for u in proposal.unmatched_columns} == {
        "Product Name",
        "Cat",
        "Bin",
    }


def test_parse_proposal_normalises_percentage_confidence():
    reply = '```json\n{"mappings": [{"raw_column": "SKU", "canonical_field": "sku", "confidence": 95}], "unmatched_columns": []}\n```'
    proposal = parse_proposal(reply, ["SKU"])
    assert proposal.mappings[0].confidence == pytest.approx(0.95)


def test_parse_proposal_repairs_malformed_json():
    """json_repair is the whole reason this works without output_schema."""
    reply = """```json
{
  "mappings": [
    {"raw_column": "SKU", "canonical_field": "sku", "confidence": 0.9,},
  ],
  "unmatched_columns": [],
}
```"""
    proposal = parse_proposal(reply, ["SKU"])
    assert proposal.mappings[0].canonical_field == "sku"


def test_parse_proposal_raises_when_there_is_no_proposal():
    with pytest.raises(ProposalParseError):
        parse_proposal("I could not work out what these columns mean.", ["SKU"])


def test_prompt_carries_sample_values_not_just_headers():
    prompt = build_prompt(
        tenant_guid="t",
        job_guid="j",
        filename="inventory.csv",
        headers=["Bin", "Qty On Hnd"],
        sample_rows=[["A-01-01-01", "40"], ["A-01-01-02", "25"]],
    )
    assert "'A-01-01-01'" in prompt
    assert "'Qty On Hnd'" in prompt


# ---------------------------------------------------------------------------
# Deterministic data quality checks (§2 step 6)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_validate_flags_a_location_code_that_does_not_exist(
    client: AsyncClient, tenant_with_bin, fake_storage
):
    auth_headers, warehouse_guid, _ = tenant_with_bin
    job_guid = await _upload(
        client, auth_headers, warehouse_guid, "locations.csv", CSV_WITH_LOCATIONS
    )

    response = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/validate",
        headers=auth_headers,
        json={"mapping": MAPPING_WITH_LOCATION},
    )
    assert response.status_code == 200
    findings = response.json()

    # The referential failure is a warning, not an error: losing a real stock row
    # over a typo'd bin code would be the worse outcome.
    assert findings["invalid_rows"] == 0
    assert findings["warning_rows"] == 1

    issues = [(i["row"], i["severity"], i["issue"]) for i in findings["issues"]]
    assert any(
        row == 3 and severity == "warning" and "Z-99-99-99" in issue
        for row, severity, issue in issues
    )
    assert not any("A-01-01-01" in issue for _, _, issue in issues)


@pytest.mark.asyncio
async def test_commit_places_stock_with_a_known_bin_and_queues_the_rest(
    client: AsyncClient, tenant_with_bin, fake_storage, db_session: AsyncSession
):
    auth_headers, warehouse_guid, _ = tenant_with_bin
    job_guid = await _upload(
        client, auth_headers, warehouse_guid, "locations.csv", CSV_WITH_LOCATIONS
    )
    await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/validate",
        headers=auth_headers,
        json={"mapping": MAPPING_WITH_LOCATION},
    )

    response = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/commit", headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json()["imported"] == 3

    inventory = (await db_session.execute(select(Inventory))).scalars().all()
    located = [row for row in inventory if row.layout_node_location_guid is not None]
    unlocated = [row for row in inventory if row.layout_node_location_guid is None]

    assert len(located) == 1 and located[0].quantity_on_hand == 40
    assert sorted(row.quantity_on_hand for row in unlocated) == [10, 25]

    # Only the unlocated stock needs putting away.
    tasks = (await db_session.execute(select(PutawayTask))).scalars().all()
    assert len(tasks) == 2
    assert response.json()["putaway_tasks_created"] == 2


# ---------------------------------------------------------------------------
# DataHub writes on commit (§2 step 8)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_commit_publishes_the_raw_upload_and_its_findings(
    client: AsyncClient, tenant_with_bin, fake_storage, fake_datahub, db_session: AsyncSession
):
    auth_headers, warehouse_guid, tenant_guid = tenant_with_bin
    job_guid = await _upload(
        client, auth_headers, warehouse_guid, "locations.csv", CSV_WITH_LOCATIONS
    )
    await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/validate",
        headers=auth_headers,
        json={"mapping": MAPPING_WITH_LOCATION},
    )
    commit = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/commit", headers=auth_headers
    )
    assert commit.status_code == 200

    expected_urn = str(raw_upload_dataset_urn(tenant_guid, job_guid))

    # -- the raw upload is registered under its deterministic URN --------
    datasets = fake_datahub.upserted_of_type("Dataset")
    assert len(datasets) == 1
    raw = datasets[0]
    assert str(raw.urn) == expected_urn
    assert {field.field_path for field in raw.schema} == set(HEADERS)
    assert raw.custom_properties["import_job_guid"] == job_guid
    # The machine-readable mapping is what a later import reads back to reuse.
    assert '"Qty On Hnd": "quantity_on_hand"' in raw.custom_properties["mapping_json"]

    # -- ownership: the agent as technical owner, the human as approver --
    owners = {owner.owner: owner.typeUrn or owner.type for owner in raw.owners}
    assert owners["urn:li:corpuser:ant-wms-data-engineer-agent"] == (
        "urn:li:ownershipType:ant-wms-ai-agent"
    )
    approver = next(urn for urn in owners if urn != "urn:li:corpuser:ant-wms-data-engineer-agent")
    assert approver.startswith("urn:li:corpuser:")

    # -- no direct raw-upload-to-table edge is written any more ----------
    # Lineage runs through the generated transform's process entity instead
    # (§3 step 4); an add_lineage call here would leave the graph showing both a
    # one-hop and a two-hop path for the same data.
    assert fake_datahub.lineage_calls == []

    # -- the findings document, attached to the raw upload ---------------
    documents = fake_datahub.upserted_of_type("Document")
    assert len(documents) == 1
    body = documents[0].text
    assert "Confirmed column mapping" in body
    assert "`Qty On Hnd` | `quantity_on_hand`" in body
    assert "Rows imported: **3**" in body
    assert [str(asset) for asset in documents[0].related_assets] == [expected_urn]

    # -- and the URN is recorded on the job ------------------------------
    job = await db_session.get(DataImportJob, uuid.UUID(job_guid))
    await db_session.refresh(job)
    assert job.raw_dataset_urn == expected_urn
    assert job.validation_findings["datahub"]["status"] == "ok"
    assert job.validation_findings["datahub"]["lineage_edges"] == 7


# ---------------------------------------------------------------------------
# Code generation (§3) — the transform as a script and as a process entity
# ---------------------------------------------------------------------------


async def _commit_with_locations(client, auth_headers, warehouse_guid):
    job_guid = await _upload(
        client, auth_headers, warehouse_guid, "locations.csv", CSV_WITH_LOCATIONS
    )
    await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/validate",
        headers=auth_headers,
        json={"mapping": MAPPING_WITH_LOCATION},
    )
    commit = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/commit", headers=auth_headers
    )
    assert commit.status_code == 200
    return job_guid, commit.json()


@pytest.mark.asyncio
async def test_commit_registers_the_transform_and_routes_lineage_through_it(
    client: AsyncClient, tenant_with_bin, fake_storage, fake_datahub, db_session: AsyncSession
):
    """§3 steps 3–4: the transform becomes a process entity, and the import's
    lineage runs raw upload → that entity → the canonical tables."""
    auth_headers, warehouse_guid, tenant_guid = tenant_with_bin
    job_guid, payload = await _commit_with_locations(client, auth_headers, warehouse_guid)

    raw_urn = str(raw_upload_dataset_urn(tenant_guid, job_guid))
    product_urn = "urn:li:dataset:(urn:li:dataPlatform:postgres,app_nwms_product,PROD)"
    inventory_urn = "urn:li:dataset:(urn:li:dataPlatform:postgres,app_nwms_inventory,PROD)"

    # -- one static flow, one job per import -----------------------------
    flows = fake_datahub.upserted_of_type("DataFlow")
    assert len(flows) == 1
    assert str(flows[0].urn) == "urn:li:dataFlow:(ant-wms-agent,ant-wms-data-import,PROD)"

    jobs = fake_datahub.upserted_of_type("DataJob")
    assert len(jobs) == 1
    job_entity = jobs[0]
    assert str(job_entity.urn) == str(import_transform_job_urn(tenant_guid, job_guid))

    # -- the routed lineage: the upload in, both tables out ---------------
    assert [str(inlet) for inlet in job_entity.inlets] == [raw_urn]
    assert [str(outlet) for outlet in job_entity.outlets] == [product_urn, inventory_urn]

    # -- column-level granularity survives the reroute --------------------
    # Dataset-level inlets/outlets alone would silently downgrade §2's per-column
    # edges, so each mapped column keeps its own field-to-field edge.
    edges = {
        (lineage.upstreams[0], lineage.downstreams[0])
        for lineage in job_entity.fine_grained_lineages
    }
    assert edges == {
        (f"urn:li:schemaField:({raw_urn},SKU)", f"urn:li:schemaField:({product_urn},sku)"),
        (
            f"urn:li:schemaField:({raw_urn},Product Name)",
            f"urn:li:schemaField:({product_urn},name)",
        ),
        (f"urn:li:schemaField:({raw_urn},Cat)", f"urn:li:schemaField:({product_urn},category)"),
        # Parentheses are structural in a URN, so the SDK percent-escapes the
        # ones inside a column name rather than emitting them raw.
        (
            f"urn:li:schemaField:({raw_urn},Unit Cost %28$%29)",
            f"urn:li:schemaField:({product_urn},unit_cost)",
        ),
        (
            f"urn:li:schemaField:({raw_urn},Reorder Pt)",
            f"urn:li:schemaField:({product_urn},reorder_point)",
        ),
        (
            f"urn:li:schemaField:({raw_urn},Qty On Hnd)",
            f"urn:li:schemaField:({inventory_urn},quantity_on_hand)",
        ),
        # A bin code feeds the FK it resolves to, not a column named after itself.
        (
            f"urn:li:schemaField:({raw_urn},Bin)",
            f"urn:li:schemaField:({inventory_urn},layout_node_location_guid)",
        ),
    }

    # -- the properties the process page has to show ----------------------
    properties = job_entity.custom_properties
    assert properties["generated_by"] == "urn:li:corpuser:ant-wms-data-engineer-agent"
    assert properties["import_job_guid"] == job_guid
    assert json.loads(properties["confidence_scores"])["quantity_on_hand"] == 1.0
    assert properties["script_path"].endswith(".py")

    # -- and both columns the schema reserved for this are populated ------
    job = await db_session.get(DataImportJob, uuid.UUID(job_guid))
    await db_session.refresh(job)
    assert job.process_urn == str(import_transform_job_urn(tenant_guid, job_guid))
    assert job.generated_script_path == properties["script_path"]

    # The edge count the wizard reports is the routed one, not a leftover.
    assert payload["datahub"]["lineage_edges"] == 7
    assert payload["datahub"]["codegen"]["status"] == "ok"
    assert payload["datahub"]["codegen"]["lineage_targets"] == [
        "app_nwms_product",
        "app_nwms_inventory",
    ]


@pytest.mark.asyncio
async def test_generated_script_serialises_this_jobs_confirmed_mapping(
    client: AsyncClient, tenant_with_bin, fake_storage, db_session: AsyncSession
):
    """§3 steps 1–2: a real, runnable artifact, stored beside the raw upload."""
    auth_headers, warehouse_guid, tenant_guid = tenant_with_bin
    job_guid, _payload = await _commit_with_locations(client, auth_headers, warehouse_guid)

    job = await db_session.get(DataImportJob, uuid.UUID(job_guid))
    await db_session.refresh(job)

    # Stored under the same tenant/job prefix as the file it transforms.
    assert job.generated_script_path.startswith(f"{tenant_guid}/{job_guid}/")
    assert job.generated_script_path.endswith(".py")
    assert job.generated_script_path in fake_storage

    script = fake_storage[job.generated_script_path].decode("utf-8")

    # It is the mapping this job confirmed, column for column — not a template.
    assert "'SKU': 'sku'," in script
    assert "'Qty On Hnd': 'quantity_on_hand'," in script
    assert "'Bin': 'location_code'," in script

    # Casts follow the column each field actually lands in.
    assert "'unit_cost': _decimal(values.get('unit_cost'))," in script
    assert "'reorder_point': _integer(values.get('reorder_point'))," in script
    assert "app_nwms_inventory.layout_node_location_guid UUID" in script

    # And the validation rules that really ran, all three kinds.
    assert "errors.append('missing sku')" in script
    assert "duplicate sku" in script
    assert "does not exist in this warehouse" in script

    # Self-contained enough to be worth calling an artifact.
    compile(script, job.generated_script_path, "exec")


@pytest.mark.asyncio
async def test_a_codegen_failure_still_leaves_the_import_and_its_script_behind(
    client: AsyncClient, tenant_with_bin, fake_storage, monkeypatch, db_session: AsyncSession
):
    """The script goes to storage and the process entity goes to GMS, so one can
    land without the other. The stored path must survive that, or the failure is
    unrecoverable rather than merely visible."""
    monkeypatch.setattr(
        "app.services.datahub_codegen_publisher.build_client",
        lambda: ExplodingDataHubClient(),
    )

    auth_headers, warehouse_guid, _ = tenant_with_bin
    job_guid, payload = await _commit_with_locations(client, auth_headers, warehouse_guid)

    assert payload["imported"] == 3
    # The raw upload still published; only the process entity did not.
    assert payload["datahub"]["status"] == "ok"
    assert payload["datahub"]["codegen"]["status"] == "failed"
    assert "GMS unreachable" in payload["datahub"]["codegen"]["error"]
    assert payload["datahub"]["lineage_edges"] == 0

    job = await db_session.get(DataImportJob, uuid.UUID(job_guid))
    await db_session.refresh(job)
    assert job.status == "completed"
    assert job.process_urn is None
    assert job.generated_script_path in fake_storage


@pytest.mark.asyncio
async def test_a_datahub_outage_does_not_fail_or_undo_the_import(
    client: AsyncClient, tenant_with_bin, fake_storage, monkeypatch, db_session: AsyncSession
):
    """Postgres is committed before any of this runs, so a catalog failure has to
    surface as a distinct status on an otherwise successful import — not as a 5xx
    for rows that are already durable."""
    monkeypatch.setattr(
        "app.services.datahub_import_publisher.build_client",
        lambda: ExplodingDataHubClient(),
    )

    auth_headers, warehouse_guid, _ = tenant_with_bin
    job_guid = await _upload(
        client, auth_headers, warehouse_guid, "locations.csv", CSV_WITH_LOCATIONS
    )
    await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/validate",
        headers=auth_headers,
        json={"mapping": MAPPING_WITH_LOCATION},
    )

    response = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/commit", headers=auth_headers
    )
    assert response.status_code == 200

    payload = response.json()
    assert payload["imported"] == 3
    assert payload["datahub"]["status"] == "failed"
    assert "GMS unreachable" in payload["datahub"]["error"]

    # The rows really are there.
    inventory = (await db_session.execute(select(Inventory))).scalars().all()
    assert len(inventory) == 3

    job = await db_session.get(DataImportJob, uuid.UUID(job_guid))
    await db_session.refresh(job)
    assert job.status == "completed"
    assert job.validation_findings["datahub"]["status"] == "failed"
