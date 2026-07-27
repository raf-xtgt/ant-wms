import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_data_import_job_model import DataImportJob
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode


@pytest_asyncio.fixture
async def context(client: AsyncClient, db_session: AsyncSession):
    """Builds a tenant with a warehouse, floor, rack node, two locations, two products."""
    setup = await client.post("/auth/setup-test-tenant")
    assert setup.status_code == 201
    body = setup.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    tenant_guid = uuid.UUID(body["tenant"]["guid"])

    warehouse = await client.post(
        "/api/nwms/warehouses",
        headers=headers,
        json={"name": "Main WH", "address": "1 Depot Way"},
    )
    warehouse_guid = uuid.UUID(warehouse.json()["guid"])

    floor = await client.post(
        "/api/nwms/wh-floors",
        headers=headers,
        json={
            "wh_guid": str(warehouse_guid),
            "floor_code": "GROUND",
            "grid_width": 10,
            "grid_height": 10,
        },
    )
    floor_guid = uuid.UUID(floor.json()["guid"])

    node = WhLayoutNode(
        tenant_guid=tenant_guid,
        warehouse_guid=warehouse_guid,
        floor_guid=floor_guid,
        category="storage",
        type="rack",
        name="R1",
        x=0,
        y=0,
        w=2,
        h=1,
    )
    db_session.add(node)
    await db_session.flush()

    locations = [
        WhLayoutNodeLocation(
            tenant_guid=tenant_guid,
            layout_node_guid=node.guid,
            location_code=code,
            row_code="A",
            aisle_code="01",
            shelf_number=1,
            bin_number=bin_number,
            qr_code_token=f"qr-{code}",
        )
        for bin_number, code in enumerate(("A-01-01-01", "A-01-01-02"), start=1)
    ]
    db_session.add_all(locations)

    widget = Product(tenant_guid=tenant_guid, sku="SKU-WIDGET", name="Blue Widget")
    gadget = Product(tenant_guid=tenant_guid, sku="SKU-GADGET", name="Red Gadget")
    db_session.add_all([widget, gadget])
    await db_session.flush()
    await db_session.commit()

    return {
        "headers": headers,
        "tenant_guid": tenant_guid,
        "warehouse_guid": warehouse_guid,
        "widget_guid": widget.guid,
        "gadget_guid": gadget.guid,
        "location_guids": [loc.guid for loc in locations],
    }


async def _make_task(
    db_session: AsyncSession,
    context,
    *,
    product_guid,
    status: str,
    suggested=None,
    confirmed=None,
    source: str = "inventory_upload",
    source_guid=None,
) -> PutawayTask:
    task = PutawayTask(
        tenant_guid=context["tenant_guid"],
        warehouse_guid=context["warehouse_guid"],
        product_guid=product_guid,
        source=source,
        source_guid=source_guid,
        quantity=40,
        suggested_location_guid=suggested,
        confirmed_location_guid=confirmed,
        status=status,
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)
    return task


@pytest.mark.asyncio
async def test_board_joins_product_and_location_display_fields(
    client: AsyncClient, db_session: AsyncSession, context
):
    """Each item carries SKU/name and both location codes without extra lookups."""
    await _make_task(
        db_session,
        context,
        product_guid=context["widget_guid"],
        status="stored",
        suggested=context["location_guids"][0],
        confirmed=context["location_guids"][1],
    )

    response = await client.get("/api/nwms/putaway-tasks/board", headers=context["headers"])
    assert response.status_code == 200

    data = response.json()
    assert len(data["items"]) == 1
    item = data["items"][0]
    assert item["product_sku"] == "SKU-WIDGET"
    assert item["product_name"] == "Blue Widget"
    assert item["suggested_location_code"] == "A-01-01-01"
    assert item["confirmed_location_code"] == "A-01-01-02"


@pytest.mark.asyncio
async def test_board_leaves_location_codes_null_when_unassigned(
    client: AsyncClient, db_session: AsyncSession, context
):
    """An unallocated task still comes back — the outer joins don't drop it."""
    await _make_task(
        db_session, context, product_guid=context["widget_guid"], status="pending"
    )

    response = await client.get("/api/nwms/putaway-tasks/board", headers=context["headers"])
    assert response.status_code == 200

    item = response.json()["items"][0]
    assert item["suggested_location_code"] is None
    assert item["confirmed_location_code"] is None


@pytest.mark.asyncio
async def test_board_counts_cover_every_status_bucket(
    client: AsyncClient, db_session: AsyncSession, context
):
    """'placed' folds stored and completed together; total covers all four."""
    for status_value in ("pending", "pending", "allocated", "stored", "completed"):
        await _make_task(
            db_session, context, product_guid=context["widget_guid"], status=status_value
        )

    response = await client.get("/api/nwms/putaway-tasks/board", headers=context["headers"])
    assert response.status_code == 200

    data = response.json()
    assert data["total"] == 5
    assert data["counts"] == {
        "total": 5,
        "unallocated": 2,
        "pending_placement": 1,
        "placed": 2,
    }


@pytest.mark.asyncio
async def test_board_counts_span_the_whole_result_set_not_just_the_page(
    client: AsyncClient, db_session: AsyncSession, context
):
    """Paginating the items must not shrink the tiles."""
    for _ in range(3):
        await _make_task(
            db_session, context, product_guid=context["widget_guid"], status="pending"
        )

    response = await client.get(
        "/api/nwms/putaway-tasks/board?limit=1", headers=context["headers"]
    )
    assert response.status_code == 200

    data = response.json()
    assert len(data["items"]) == 1
    assert data["total"] == 3
    assert data["counts"]["unallocated"] == 3


@pytest.mark.asyncio
async def test_board_search_matches_sku_or_name_case_insensitively(
    client: AsyncClient, db_session: AsyncSession, context
):
    """Search filters items and counts alike."""
    await _make_task(
        db_session, context, product_guid=context["widget_guid"], status="pending"
    )
    await _make_task(
        db_session, context, product_guid=context["gadget_guid"], status="allocated"
    )

    by_name = await client.get(
        "/api/nwms/putaway-tasks/board?search=red gad", headers=context["headers"]
    )
    assert by_name.status_code == 200
    data = by_name.json()
    assert [item["product_sku"] for item in data["items"]] == ["SKU-GADGET"]
    assert data["counts"] == {
        "total": 1,
        "unallocated": 0,
        "pending_placement": 1,
        "placed": 0,
    }

    by_sku = await client.get(
        "/api/nwms/putaway-tasks/board?search=sku-widget", headers=context["headers"]
    )
    assert [item["product_sku"] for item in by_sku.json()["items"]] == ["SKU-WIDGET"]


@pytest.mark.asyncio
async def test_board_filters_by_warehouse_and_source(
    client: AsyncClient, db_session: AsyncSession, context
):
    await _make_task(
        db_session,
        context,
        product_guid=context["widget_guid"],
        status="pending",
        source="grn_item",
    )
    await _make_task(
        db_session, context, product_guid=context["widget_guid"], status="pending"
    )

    filtered = await client.get(
        "/api/nwms/putaway-tasks/board?source=grn_item", headers=context["headers"]
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1

    other_warehouse = await client.post(
        "/api/nwms/warehouses",
        headers=context["headers"],
        json={"name": "Overflow WH", "address": "2 Depot Way"},
    )
    empty = await client.get(
        f"/api/nwms/putaway-tasks/board?warehouse_guid={other_warehouse.json()['guid']}",
        headers=context["headers"],
    )
    assert empty.json()["total"] == 0
    assert empty.json()["items"] == []


@pytest.mark.asyncio
async def test_board_preserves_source_label(
    client: AsyncClient, db_session: AsyncSession, context
):
    """The joined query must not regress the label the list endpoint resolves."""
    job = DataImportJob(
        tenant_guid=context["tenant_guid"],
        warehouse_guid=context["warehouse_guid"],
        filename="dummy_inventory_sample.csv",
        storage_path="uploads/dummy_inventory_sample.csv",
        status="committed",
    )
    db_session.add(job)
    await db_session.flush()

    await _make_task(
        db_session,
        context,
        product_guid=context["widget_guid"],
        status="pending",
        source="inventory_upload",
        source_guid=job.guid,
    )

    response = await client.get("/api/nwms/putaway-tasks/board", headers=context["headers"])
    assert response.status_code == 200
    assert (
        response.json()["items"][0]["source_label"]
        == "Inventory Upload — dummy_inventory_sample.csv"
    )


@pytest.mark.asyncio
async def test_board_is_tenant_scoped(client: AsyncClient, db_session: AsyncSession, context):
    """Another tenant's tasks never leak into items or counts."""
    await _make_task(
        db_session, context, product_guid=context["widget_guid"], status="pending"
    )

    other = await client.post("/auth/setup-test-tenant")
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}

    response = await client.get("/api/nwms/putaway-tasks/board", headers=other_headers)
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["counts"]["total"] == 0


@pytest.mark.asyncio
async def test_board_route_is_not_shadowed_by_the_task_guid_route(
    client: AsyncClient, context
):
    """'board' must not be parsed as a {task_guid} path parameter."""
    response = await client.get("/api/nwms/putaway-tasks/board", headers=context["headers"])
    assert response.status_code == 200
    assert "items" in response.json()
