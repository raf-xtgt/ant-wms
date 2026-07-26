import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_inventory_model import Inventory
from app.models.user import User
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode


@pytest_asyncio.fixture
async def context(client: AsyncClient, db_session: AsyncSession):
    """Builds a tenant with a warehouse, floor, rack node, and two locations."""
    setup = await client.post("/auth/setup-test-tenant")
    assert setup.status_code == 201
    body = setup.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    tenant_guid = uuid.UUID(body["tenant"]["guid"])
    user_guid = uuid.UUID(body["user"]["guid"])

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

    product = Product(tenant_guid=tenant_guid, sku="SKU-1", name="Widget")
    db_session.add(product)
    await db_session.flush()
    await db_session.commit()

    return {
        "headers": headers,
        "tenant_guid": tenant_guid,
        "user_guid": user_guid,
        "warehouse_guid": warehouse_guid,
        "product_guid": product.guid,
        "location_guids": [loc.guid for loc in locations],
    }


async def _make_task(
    db_session: AsyncSession, context, *, status: str, inventory_guid=None, suggested=True
) -> PutawayTask:
    task = PutawayTask(
        tenant_guid=context["tenant_guid"],
        warehouse_guid=context["warehouse_guid"],
        product_guid=context["product_guid"],
        inventory_guid=inventory_guid,
        source="inventory_upload",
        quantity=40,
        suggested_location_guid=context["location_guids"][0] if suggested else None,
        status=status,
    )
    db_session.add(task)
    await db_session.commit()
    await db_session.refresh(task)
    return task


@pytest.mark.asyncio
async def test_confirm_placement_locates_the_linked_inventory_row(
    client: AsyncClient, db_session: AsyncSession, context
):
    """The linked unlocated row is moved, not duplicated."""
    inventory = Inventory(
        tenant_guid=context["tenant_guid"],
        product_guid=context["product_guid"],
        layout_node_location_guid=None,
        quantity_on_hand=40,
    )
    db_session.add(inventory)
    await db_session.commit()

    task = await _make_task(db_session, context, status="allocated", inventory_guid=inventory.guid)

    response = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/confirm-placement", headers=context["headers"]
    )
    assert response.status_code == 200

    data = response.json()
    assert data["status"] == "stored"
    assert data["confirmed_location_guid"] == str(context["location_guids"][0])
    assert data["assigned_user_guid"] == str(context["user_guid"])

    rows = (await db_session.execute(select(Inventory))).scalars().all()
    for row in rows:
        await db_session.refresh(row)
    assert len(rows) == 1
    assert rows[0].guid == inventory.guid
    assert rows[0].layout_node_location_guid == context["location_guids"][0]
    assert rows[0].quantity_on_hand == 40


@pytest.mark.asyncio
async def test_confirm_placement_creates_row_when_task_has_no_inventory_link(
    client: AsyncClient, db_session: AsyncSession, context
):
    """Legacy/manual tasks with no linked row get a new located inventory row."""
    task = await _make_task(db_session, context, status="allocated")

    response = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/confirm-placement", headers=context["headers"]
    )
    assert response.status_code == 200

    rows = (await db_session.execute(select(Inventory))).scalars().all()
    assert len(rows) == 1
    assert rows[0].layout_node_location_guid == context["location_guids"][0]
    assert rows[0].quantity_on_hand == 40
    assert rows[0].product_guid == context["product_guid"]


@pytest.mark.asyncio
async def test_confirm_placement_honours_location_override(
    client: AsyncClient, db_session: AsyncSession, context
):
    """A body override wins over the suggested location."""
    task = await _make_task(db_session, context, status="allocated")
    override = context["location_guids"][1]

    response = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/confirm-placement",
        headers=context["headers"],
        json={"location_guid": str(override)},
    )
    assert response.status_code == 200
    assert response.json()["confirmed_location_guid"] == str(override)

    rows = (await db_session.execute(select(Inventory))).scalars().all()
    assert rows[0].layout_node_location_guid == override


@pytest.mark.asyncio
async def test_confirm_placement_preserves_existing_assignee(
    client: AsyncClient, db_session: AsyncSession, context
):
    """assigned_user_guid is an audit trail, but never overwrites a real assignee."""
    picker = User(email="picker@antwms.com", hashed_password="x", status="active")
    db_session.add(picker)
    await db_session.flush()

    task = await _make_task(db_session, context, status="allocated")
    task.assigned_user_guid = picker.guid
    await db_session.commit()

    # The confirming user is the authenticated one, who is NOT the assignee
    assert picker.guid != context["user_guid"]

    response = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/confirm-placement", headers=context["headers"]
    )
    assert response.status_code == 200
    assert response.json()["assigned_user_guid"] == str(picker.guid)


@pytest.mark.asyncio
async def test_confirm_placement_records_confirmer_when_unassigned(
    client: AsyncClient, db_session: AsyncSession, context
):
    """With no existing assignee, the confirming user is recorded."""
    task = await _make_task(db_session, context, status="allocated")
    assert task.assigned_user_guid is None

    response = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/confirm-placement", headers=context["headers"]
    )
    assert response.status_code == 200
    assert response.json()["assigned_user_guid"] == str(context["user_guid"])


@pytest.mark.asyncio
async def test_confirm_placement_rejects_wrong_status(
    client: AsyncClient, db_session: AsyncSession, context
):
    task = await _make_task(db_session, context, status="pending")

    response = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/confirm-placement", headers=context["headers"]
    )
    assert response.status_code == 409
    assert "allocated" in response.json()["detail"]

    # No inventory written on the rejected path
    rows = (await db_session.execute(select(Inventory))).scalars().all()
    assert rows == []


@pytest.mark.asyncio
async def test_confirm_placement_rejects_missing_location(
    client: AsyncClient, db_session: AsyncSession, context
):
    task = await _make_task(db_session, context, status="allocated", suggested=False)

    response = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/confirm-placement", headers=context["headers"]
    )
    assert response.status_code == 409
    assert "location_guid" in response.json()["detail"]


@pytest.mark.asyncio
async def test_confirm_placement_is_not_repeatable(
    client: AsyncClient, db_session: AsyncSession, context
):
    """A second confirm is a 409, so stock can't be double-located."""
    task = await _make_task(db_session, context, status="allocated")

    first = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/confirm-placement", headers=context["headers"]
    )
    assert first.status_code == 200

    second = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/confirm-placement", headers=context["headers"]
    )
    assert second.status_code == 409

    rows = (await db_session.execute(select(Inventory))).scalars().all()
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_confirm_placement_unknown_task_is_404(client: AsyncClient, context):
    response = await client.post(
        f"/api/nwms/putaway-tasks/{uuid.uuid4()}/confirm-placement", headers=context["headers"]
    )
    assert response.status_code == 404
