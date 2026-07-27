import io
import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_grn_import_job_model import GrnImportJob
from app.models.app_nwms_grn_item_model import GrnItem
from app.models.app_nwms_grn_model import Grn
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.services.storage_service import StorageService

BASE = "/api/nwms/grn-import-jobs"

# Rows 2-3 resolve cleanly, 4 is an unknown SKU, 5 has no quantity,
# 6 has a bad quantity, 7 points at a location that does not exist.
CSV_CONTENT = b"""Item Code,Item Name,Batch,Expiry,Qty,Bin
KNOWN-1,Known One,B-1,2027-01-31,10,A-01-01-01
KNOWN-2,Known Two,,,5,
NEW-1,Brand New Thing,,,7,
KNOWN-1,Known One,,,,
KNOWN-2,Known Two,,,-3,
KNOWN-1,Known One,,,4,NOPE-99
"""

MAPPING = {
    "Item Code": "sku",
    "Item Name": "product_name",
    "Batch": "batch_number",
    "Expiry": "expiration_date",
    "Qty": "quantity_received",
    "Bin": "location_code",
}


@pytest.fixture
def fake_storage(monkeypatch):
    """Replaces Supabase Storage with an in-memory object store keyed by path."""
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
async def context(client: AsyncClient, db_session: AsyncSession):
    """Tenant with a warehouse, one storage location, and two known products."""
    setup = await client.post("/auth/setup-test-tenant")
    assert setup.status_code == 201
    body = setup.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    tenant_guid = uuid.UUID(body["tenant"]["guid"])

    warehouse = await client.post(
        "/api/nwms/warehouses", headers=headers, json={"name": "GRN Import WH"}
    )
    warehouse_guid = uuid.UUID(warehouse.json()["guid"])

    floor = await client.post(
        "/api/nwms/wh-floors",
        headers=headers,
        json={"wh_guid": str(warehouse_guid), "floor_code": "GROUND"},
    )
    node = WhLayoutNode(
        tenant_guid=tenant_guid,
        warehouse_guid=warehouse_guid,
        floor_guid=uuid.UUID(floor.json()["guid"]),
        category="storage",
        type="rack",
        name="R1",
        x=0,
        y=0,
        w=1,
        h=1,
    )
    db_session.add(node)
    await db_session.flush()

    location = WhLayoutNodeLocation(
        tenant_guid=tenant_guid,
        layout_node_guid=node.guid,
        location_code="A-01-01-01",
        row_code="A",
        aisle_code="01",
        shelf_number=1,
        bin_number=1,
        qr_code_token="qr-import-1",
    )
    db_session.add(location)
    db_session.add_all(
        [
            Product(tenant_guid=tenant_guid, sku="KNOWN-1", name="Known One"),
            Product(tenant_guid=tenant_guid, sku="KNOWN-2", name="Known Two"),
        ]
    )
    await db_session.commit()
    await db_session.refresh(location)

    return {
        "headers": headers,
        "tenant_guid": tenant_guid,
        "warehouse_guid": str(warehouse_guid),
        "location_guid": location.guid,
    }


async def _upload(client, context, content=CSV_CONTENT, filename="grn.csv"):
    response = await client.post(
        f"{BASE}/upload",
        headers=context["headers"],
        data={"warehouse_guid": context["warehouse_guid"]},
        files={"file": (filename, content, "text/csv")},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _validate(client, context, job_guid, mapping=None):
    return await client.post(
        f"{BASE}/{job_guid}/validate",
        headers=context["headers"],
        json={"mapping": mapping or MAPPING},
    )


async def _commit(client, context, job_guid, resolutions=None):
    return await client.post(
        f"{BASE}/{job_guid}/commit",
        headers=context["headers"],
        json={"unknown_sku_resolutions": resolutions or {}},
    )


def _xlsx_bytes(rows: list[list]) -> bytes:
    workbook = Workbook()
    worksheet = workbook.active
    for row in rows:
        worksheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@pytest.mark.asyncio
async def test_upload_stores_file_and_previews_columns(client: AsyncClient, context, fake_storage):
    data = await _upload(client, context)
    assert data["headers"] == ["Item Code", "Item Name", "Batch", "Expiry", "Qty", "Bin"]
    assert len(data["sample_rows"]) == 6
    assert data["warehouse_guid"] == context["warehouse_guid"]
    assert data["storage_path"].endswith("/grn.csv")
    assert fake_storage[data["storage_path"]] == CSV_CONTENT


@pytest.mark.asyncio
async def test_upload_rejects_unsupported_extension(client: AsyncClient, context, fake_storage):
    response = await client.post(
        f"{BASE}/upload",
        headers=context["headers"],
        data={"warehouse_guid": context["warehouse_guid"]},
        files={"file": ("notes.txt", b"nope", "text/plain")},
    )
    assert response.status_code == 400
    assert "csv" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_validate_separates_unknown_skus_from_fatal_issues(
    client: AsyncClient, context, fake_storage, db_session: AsyncSession
):
    """An unresolvable SKU is a question for the user; a bad location is an error."""
    job_guid = (await _upload(client, context))["job_guid"]
    response = await _validate(client, context, job_guid)
    assert response.status_code == 200

    findings = response.json()
    assert findings["total_rows"] == 6
    assert findings["valid_rows"] == 3  # rows 2, 3, 4 (the unknown SKU is still valid)
    assert findings["invalid_rows"] == 3  # rows 5, 6, 7

    # The unknown SKU is reported for resolution, not as a blocking issue.
    assert findings["unknown_skus"] == [{"row": 4, "sku": "NEW-1"}]

    errors = {(i["row"], i["issue"]) for i in findings["issues"] if i["severity"] == "error"}
    assert (5, "missing quantity_received") in errors
    assert any(row == 6 and "quantity_received" in issue for row, issue in errors)
    assert (7, "location_code 'NOPE-99' does not exist in this warehouse") in errors
    # An unknown SKU must never appear as an error.
    assert not any("NEW-1" in issue for _, issue in errors)

    job = await db_session.get(GrnImportJob, uuid.UUID(job_guid))
    await db_session.refresh(job)
    assert job.status == "validated"
    assert job.mapping_json == MAPPING
    assert job.validation_findings["unknown_skus"] == [{"row": 4, "sku": "NEW-1"}]


@pytest.mark.asyncio
async def test_validate_rejects_mapping_without_required_fields(
    client: AsyncClient, context, fake_storage
):
    job_guid = (await _upload(client, context))["job_guid"]
    response = await _validate(client, context, job_guid, mapping={"Item Code": "sku"})
    assert response.status_code == 400
    assert "quantity_received" in response.json()["detail"]


@pytest.mark.asyncio
async def test_commit_creates_one_finalized_grn_with_downstream_records(
    client: AsyncClient, context, fake_storage, db_session: AsyncSession
):
    """The whole file lands as a single FINAL GRN plus inventory and putaway work."""
    job_guid = (await _upload(client, context))["job_guid"]
    await _validate(client, context, job_guid)

    response = await _commit(client, context, job_guid, resolutions={"4": "create"})
    assert response.status_code == 200, response.text

    result = response.json()
    assert result["grn_number"] == "GRN-10000"
    assert result["items_created"] == 3
    assert result["products_created"] == 1
    assert result["skipped_count"] == 3

    grn = await db_session.get(Grn, uuid.UUID(result["grn_guid"]))
    await db_session.refresh(grn)
    assert grn.doc_status == "FINAL"
    assert str(grn.warehouse_guid) == context["warehouse_guid"]

    items = (await db_session.execute(select(GrnItem).order_by(GrnItem.quantity_received))).scalars().all()
    assert [i.quantity_received for i in items] == [5, 7, 10]

    # Row 2's batch, expiry and bin all survive the round trip.
    row_two = next(i for i in items if i.quantity_received == 10)
    assert row_two.batch_number == "B-1"
    assert row_two.expiration_date.date().isoformat() == "2027-01-31"
    assert row_two.target_location_guid == context["location_guid"]

    # create_downstream_records ran: one unlocated inventory row + task per line.
    inventory = (await db_session.execute(select(Inventory))).scalars().all()
    tasks = (await db_session.execute(select(PutawayTask))).scalars().all()
    assert len(inventory) == 3
    assert all(i.layout_node_location_guid is None for i in inventory)
    assert len(tasks) == 3
    assert all(t.source == "grn_item" for t in tasks)
    assert {t.inventory_guid for t in tasks} == {i.guid for i in inventory}
    # Only the line with a resolved bin is pre-allocated.
    assert sorted(t.status for t in tasks) == ["allocated", "pending", "pending"]

    job = await db_session.get(GrnImportJob, uuid.UUID(job_guid))
    await db_session.refresh(job)
    assert job.status == "committed"
    assert job.grn_guid == grn.guid


@pytest.mark.asyncio
async def test_unknown_sku_defaults_to_skip_without_a_resolution(
    client: AsyncClient, context, fake_storage, db_session: AsyncSession
):
    """An empty resolution map must never silently invent products."""
    job_guid = (await _upload(client, context))["job_guid"]
    await _validate(client, context, job_guid)

    result = (await _commit(client, context, job_guid)).json()
    assert result["items_created"] == 2
    assert result["products_created"] == 0
    assert result["skipped_count"] == 4

    skus = (await db_session.execute(select(Product.sku))).scalars().all()
    assert "NEW-1" not in skus


@pytest.mark.asyncio
async def test_explicit_skip_resolution_excludes_the_row(
    client: AsyncClient, context, fake_storage, db_session: AsyncSession
):
    job_guid = (await _upload(client, context))["job_guid"]
    await _validate(client, context, job_guid)

    result = (await _commit(client, context, job_guid, resolutions={"4": "skip"})).json()
    assert result["items_created"] == 2
    assert result["products_created"] == 0

    skus = (await db_session.execute(select(Product.sku))).scalars().all()
    assert "NEW-1" not in skus


@pytest.mark.asyncio
async def test_created_product_takes_its_name_from_the_file(
    client: AsyncClient, context, fake_storage, db_session: AsyncSession
):
    job_guid = (await _upload(client, context))["job_guid"]
    await _validate(client, context, job_guid)
    await _commit(client, context, job_guid, resolutions={"4": "create"})

    product = (
        await db_session.execute(select(Product).where(Product.sku == "NEW-1"))
    ).scalar_one()
    assert product.name == "Brand New Thing"


@pytest.mark.asyncio
async def test_created_product_falls_back_to_the_sku_when_unnamed(
    client: AsyncClient, context, fake_storage, db_session: AsyncSession
):
    content = b"Item Code,Qty\nNAMELESS-1,3\n"
    job_guid = (await _upload(client, context, content=content))["job_guid"]
    await _validate(
        client, context, job_guid, mapping={"Item Code": "sku", "Qty": "quantity_received"}
    )
    await _commit(client, context, job_guid, resolutions={"2": "create"})

    product = (
        await db_session.execute(select(Product).where(Product.sku == "NAMELESS-1"))
    ).scalar_one()
    assert product.name == "NAMELESS-1"


@pytest.mark.asyncio
async def test_commit_requires_a_confirmed_mapping(client: AsyncClient, context, fake_storage):
    job_guid = (await _upload(client, context))["job_guid"]
    response = await _commit(client, context, job_guid)
    assert response.status_code == 409
    assert "validate" in response.json()["detail"]


@pytest.mark.asyncio
async def test_committing_twice_is_a_conflict(client: AsyncClient, context, fake_storage):
    """Without this guard a re-post would mint a second GRN from the same file."""
    job_guid = (await _upload(client, context))["job_guid"]
    await _validate(client, context, job_guid)
    assert (await _commit(client, context, job_guid)).status_code == 200

    second = await _commit(client, context, job_guid)
    assert second.status_code == 409
    assert "already been committed" in second.json()["detail"]


@pytest.mark.asyncio
async def test_grn_numbering_continues_past_manually_created_grns(
    client: AsyncClient, context, fake_storage
):
    """The import reuses GrnService numbering, so the two flows share one sequence."""
    manual = await client.post(
        "/api/nwms/grns",
        headers=context["headers"],
        json={"warehouse_guid": context["warehouse_guid"]},
    )
    assert manual.json()["grn_number"] == "GRN-10000"

    job_guid = (await _upload(client, context))["job_guid"]
    await _validate(client, context, job_guid)
    result = (await _commit(client, context, job_guid)).json()
    assert result["grn_number"] == "GRN-10001"


@pytest.mark.asyncio
async def test_xlsx_round_trip(client: AsyncClient, context, fake_storage, db_session: AsyncSession):
    """The .xlsx path streams via the shared openpyxl reader."""
    content = _xlsx_bytes(
        [
            ["Item Code", "Qty"],
            ["KNOWN-1", 12],
            ["KNOWN-2", 8],
            [None, None],
        ]
    )
    upload = await client.post(
        f"{BASE}/upload",
        headers=context["headers"],
        data={"warehouse_guid": context["warehouse_guid"]},
        files={
            "file": (
                "grn.xlsx",
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert upload.status_code == 201
    assert len(upload.json()["sample_rows"]) == 2

    job_guid = upload.json()["job_guid"]
    mapping = {"Item Code": "sku", "Qty": "quantity_received"}
    findings = await _validate(client, context, job_guid, mapping=mapping)
    assert findings.json()["total_rows"] == 2
    assert findings.json()["valid_rows"] == 2

    result = (await _commit(client, context, job_guid)).json()
    assert result["items_created"] == 2

    items = (await db_session.execute(select(GrnItem))).scalars().all()
    assert sorted(i.quantity_received for i in items) == [8, 12]


@pytest.mark.asyncio
async def test_locations_from_another_warehouse_do_not_resolve(
    client: AsyncClient, context, fake_storage
):
    """Location lookup is scoped to the job's warehouse, not just the tenant."""
    other = await client.post(
        "/api/nwms/warehouses", headers=context["headers"], json={"name": "Other WH"}
    )
    response = await client.post(
        f"{BASE}/upload",
        headers=context["headers"],
        data={"warehouse_guid": other.json()["guid"]},
        files={"file": ("grn.csv", CSV_CONTENT, "text/csv")},
    )
    job_guid = response.json()["job_guid"]

    findings = (await _validate(client, context, job_guid)).json()
    errors = {(i["row"], i["issue"]) for i in findings["issues"] if i["severity"] == "error"}
    # Row 2's bin exists, but under the *other* warehouse — so it must not resolve.
    assert any(row == 2 and "A-01-01-01" in issue for row, issue in errors)


@pytest.mark.asyncio
async def test_import_jobs_are_tenant_scoped(client: AsyncClient, context, fake_storage):
    job_guid = (await _upload(client, context))["job_guid"]

    other = await client.post("/auth/setup-test-tenant")
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}

    assert (await client.get(f"{BASE}/{job_guid}", headers=other_headers)).status_code == 404
    assert (await client.get(BASE, headers=other_headers)).json() == []


@pytest.mark.asyncio
async def test_unknown_sku_is_not_reported_for_an_otherwise_invalid_row(
    client: AsyncClient, context, fake_storage
):
    """A row that is already being skipped shouldn't ask the user a pointless question."""
    content = b"Item Code,Qty\nGHOST-1,\n"
    job_guid = (await _upload(client, context, content=content))["job_guid"]
    findings = (
        await _validate(
            client, context, job_guid, mapping={"Item Code": "sku", "Qty": "quantity_received"}
        )
    ).json()

    assert findings["invalid_rows"] == 1
    assert findings["unknown_skus"] == []
