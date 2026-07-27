import io
import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_data_import_job_model import DataImportJob
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_product_model import Product
from app.services.storage_service import StorageService

CSV_CONTENT = b"""SKU Code,Product Name,Description,Category,Cost,Reorder,Qty
WID-1,Widget One,First widget,tools,12.50,5,100
WID-2,Widget Two,,tools,3,10,0
,No Sku Row,,tools,1,1,1
WID-1,Widget One Duplicate,,tools,1,1,1
WID-3,Widget Three,,tools,not-a-number,1,5
WID-4,Widget Four,,tools,2.00,not-an-int,7
"""

MAPPING = {
    "SKU Code": "sku",
    "Product Name": "name",
    "Description": "description",
    "Category": "category",
    "Cost": "unit_cost",
    "Reorder": "reorder_point",
    "Qty": "quantity_on_hand",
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
async def setup_test_data(client: AsyncClient):
    response = await client.post("/auth/setup-test-tenant")
    assert response.status_code == 201
    token = response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    
    # Create warehouse required for upload
    wh_res = await client.post("/api/nwms/warehouses", json={"name": "Import Test WH"}, headers=headers)
    assert wh_res.status_code == 201
    warehouse_guid = wh_res.json()["guid"]

    return headers, warehouse_guid


def _xlsx_bytes(rows: list[list]) -> bytes:
    workbook = Workbook()
    worksheet = workbook.active
    for row in rows:
        worksheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@pytest.mark.asyncio
async def test_upload_returns_headers_and_capped_sample(
    client: AsyncClient, setup_test_data, fake_storage
):
    """Upload stores the raw file and previews only the header plus sample rows."""
    auth_headers, warehouse_guid = setup_test_data
    response = await client.post(
        "/api/nwms/data-import-jobs/upload",
        headers=auth_headers,
        data={"warehouse_guid": warehouse_guid},
        files={"file": ("inventory.csv", CSV_CONTENT, "text/csv")},
    )
    assert response.status_code == 201

    data = response.json()
    assert data["headers"] == ["SKU Code", "Product Name", "Description", "Category", "Cost", "Reorder", "Qty"]
    assert len(data["sample_rows"]) == 6
    assert data["sample_rows"][0][0] == "WID-1"

    # The raw file is the staging artifact, stored under {tenant}/{job}/{filename}
    assert data["storage_path"].endswith("/inventory.csv")
    assert fake_storage[data["storage_path"]] == CSV_CONTENT


@pytest.mark.asyncio
async def test_upload_rejects_unsupported_extension(client: AsyncClient, setup_test_data, fake_storage):
    auth_headers, warehouse_guid = setup_test_data
    response = await client.post(
        "/api/nwms/data-import-jobs/upload",
        headers=auth_headers,
        data={"warehouse_guid": warehouse_guid},
        files={"file": ("notes.txt", b"nope", "text/plain")},
    )
    assert response.status_code == 400
    assert "csv" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_validate_flags_each_row_level_check(
    client: AsyncClient, setup_test_data, fake_storage, db_session: AsyncSession
):
    """Every row is streamed and checked; findings are persisted onto the job."""
    auth_headers, warehouse_guid = setup_test_data
    upload = await client.post(
        "/api/nwms/data-import-jobs/upload",
        headers=auth_headers,
        data={"warehouse_guid": warehouse_guid},
        files={"file": ("inventory.csv", CSV_CONTENT, "text/csv")},
    )
    job_guid = upload.json()["job_guid"]

    response = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/validate",
        headers=auth_headers,
        json={"mapping": MAPPING},
    )
    assert response.status_code == 200

    findings = response.json()
    assert findings["total_rows"] == 6
    assert findings["valid_rows"] == 2
    assert findings["invalid_rows"] == 4

    issues = {(issue["row"], issue["issue"]) for issue in findings["issues"]}
    assert (4, "missing sku") in issues
    assert (5, "duplicate sku 'WID-1' within file") in issues
    assert any("unit_cost" in issue for _, issue in issues)
    assert any("reorder_point" in issue for _, issue in issues)

    job = await db_session.get(DataImportJob, uuid.UUID(job_guid))
    await db_session.refresh(job)
    assert job.status == "validating"
    assert job.mapping_json == MAPPING
    assert job.validation_findings["invalid_rows"] == 4


@pytest.mark.asyncio
async def test_validate_rejects_mapping_without_required_fields(
    client: AsyncClient, setup_test_data, fake_storage
):
    auth_headers, warehouse_guid = setup_test_data
    upload = await client.post(
        "/api/nwms/data-import-jobs/upload",
        headers=auth_headers,
        data={"warehouse_guid": warehouse_guid},
        files={"file": ("inventory.csv", CSV_CONTENT, "text/csv")},
    )
    job_guid = upload.json()["job_guid"]

    response = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/validate",
        headers=auth_headers,
        json={"mapping": {"SKU Code": "sku"}},
    )
    assert response.status_code == 400
    assert "name" in response.json()["detail"]


@pytest.mark.asyncio
async def test_commit_writes_products_and_unlocated_inventory(
    client: AsyncClient, setup_test_data, fake_storage, db_session: AsyncSession
):
    """Valid rows become products plus inventory with no location and no batch."""
    auth_headers, warehouse_guid = setup_test_data
    upload = await client.post(
        "/api/nwms/data-import-jobs/upload",
        headers=auth_headers,
        data={"warehouse_guid": warehouse_guid},
        files={"file": ("inventory.csv", CSV_CONTENT, "text/csv")},
    )
    job_guid = upload.json()["job_guid"]

    await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/validate",
        headers=auth_headers,
        json={"mapping": MAPPING},
    )

    response = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/commit", headers=auth_headers
    )
    assert response.status_code == 200

    result = response.json()
    assert result["imported"] == 2
    assert result["skipped"] == 4
    assert result["products_created"] == 2

    products = (await db_session.execute(select(Product).order_by(Product.sku))).scalars().all()
    assert [p.sku for p in products] == ["WID-1", "WID-2"]
    assert products[0].name == "Widget One"
    assert float(products[0].unit_cost) == 12.50
    assert products[0].reorder_point == 5

    # WID-1 has qty 100; WID-2 has qty 0 so no inventory row is written
    inventory = (await db_session.execute(select(Inventory))).scalars().all()
    assert len(inventory) == 1
    assert inventory[0].quantity_on_hand == 100
    assert inventory[0].layout_node_location_guid is None
    assert inventory[0].batch_guid is None

    job = await db_session.get(DataImportJob, uuid.UUID(job_guid))
    await db_session.refresh(job)
    assert job.status == "completed"
    assert job.validation_findings["imported"] == 2


@pytest.mark.asyncio
async def test_second_import_updates_existing_products(
    client: AsyncClient, setup_test_data, fake_storage, db_session: AsyncSession
):
    """A SKU that already exists is a warning, not an error — commit upserts it."""
    auth_headers, warehouse_guid = setup_test_data
    first = await client.post(
        "/api/nwms/data-import-jobs/upload",
        headers=auth_headers,
        data={"warehouse_guid": warehouse_guid},
        files={"file": ("inventory.csv", CSV_CONTENT, "text/csv")},
    )
    first_guid = first.json()["job_guid"]
    await client.post(
        f"/api/nwms/data-import-jobs/{first_guid}/validate",
        headers=auth_headers,
        json={"mapping": MAPPING},
    )
    await client.post(f"/api/nwms/data-import-jobs/{first_guid}/commit", headers=auth_headers)

    updated_csv = b"""SKU Code,Product Name,Description,Category,Cost,Reorder,Qty
WID-1,Widget One Renamed,,tools,20.00,9,25
"""
    second = await client.post(
        "/api/nwms/data-import-jobs/upload",
        headers=auth_headers,
        data={"warehouse_guid": warehouse_guid},
        files={"file": ("inventory2.csv", updated_csv, "text/csv")},
    )
    second_guid = second.json()["job_guid"]

    findings = await client.post(
        f"/api/nwms/data-import-jobs/{second_guid}/validate",
        headers=auth_headers,
        json={"mapping": MAPPING},
    )
    assert findings.json()["warning_rows"] == 1
    assert findings.json()["invalid_rows"] == 0

    commit = await client.post(
        f"/api/nwms/data-import-jobs/{second_guid}/commit", headers=auth_headers
    )
    assert commit.json()["products_updated"] == 1
    assert commit.json()["products_created"] == 0

    product = (
        await db_session.execute(select(Product).where(Product.sku == "WID-1"))
    ).scalar_one()
    await db_session.refresh(product)
    assert product.name == "Widget One Renamed"
    assert float(product.unit_cost) == 20.00

    # Second import adds another unlocated inventory row for the new quantity
    inventory = (await db_session.execute(select(Inventory))).scalars().all()
    assert sorted(i.quantity_on_hand for i in inventory) == [25, 100]


@pytest.mark.asyncio
async def test_xlsx_upload_validate_and_commit(
    client: AsyncClient, setup_test_data, fake_storage, db_session: AsyncSession
):
    """The .xlsx path streams via openpyxl read-only mode."""
    auth_headers, warehouse_guid = setup_test_data
    content = _xlsx_bytes(
        [
            ["SKU Code", "Product Name", "Cost", "Qty"],
            ["XL-1", "Excel Widget", 4.25, 12],
            ["XL-2", "Excel Gadget", 0, 0],
            [None, None, None, None],
        ]
    )

    upload = await client.post(
        "/api/nwms/data-import-jobs/upload",
        headers=auth_headers,
        data={"warehouse_guid": warehouse_guid},
        files={
            "file": (
                "inventory.xlsx",
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert upload.status_code == 201
    assert upload.json()["headers"] == ["SKU Code", "Product Name", "Cost", "Qty"]
    # The trailing all-empty row is skipped, not previewed
    assert len(upload.json()["sample_rows"]) == 2

    job_guid = upload.json()["job_guid"]
    mapping = {
        "SKU Code": "sku",
        "Product Name": "name",
        "Cost": "unit_cost",
        "Qty": "quantity_on_hand",
    }

    findings = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/validate",
        headers=auth_headers,
        json={"mapping": mapping},
    )
    assert findings.json()["total_rows"] == 2
    assert findings.json()["valid_rows"] == 2

    commit = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/commit", headers=auth_headers
    )
    assert commit.json()["imported"] == 2

    products = (await db_session.execute(select(Product).order_by(Product.sku))).scalars().all()
    assert [p.sku for p in products] == ["XL-1", "XL-2"]


@pytest.mark.asyncio
async def test_commit_requires_confirmed_mapping(client: AsyncClient, setup_test_data, fake_storage):
    auth_headers, warehouse_guid = setup_test_data
    upload = await client.post(
        "/api/nwms/data-import-jobs/upload",
        headers=auth_headers,
        data={"warehouse_guid": warehouse_guid},
        files={"file": ("inventory.csv", CSV_CONTENT, "text/csv")},
    )
    job_guid = upload.json()["job_guid"]

    response = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/commit", headers=auth_headers
    )
    assert response.status_code == 409
    assert "validate" in response.json()["detail"]
    assert "validate" in response.json()["detail"]
