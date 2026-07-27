import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_putaway_task_model import PutawayTask


@pytest_asyncio.fixture
async def context(client: AsyncClient, db_session: AsyncSession):
    """Builds a tenant with a warehouse and one product."""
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
    warehouse_guid = warehouse.json()["guid"]

    widget = Product(tenant_guid=tenant_guid, sku="SKU-WIDGET", name="Blue Widget")
    db_session.add(widget)
    await db_session.commit()
    await db_session.refresh(widget)

    return {
        "headers": headers,
        "tenant_guid": tenant_guid,
        "warehouse_guid": warehouse_guid,
        "widget_guid": str(widget.guid),
    }


async def _create_grn(client: AsyncClient, context) -> dict:
    response = await client.post(
        "/api/nwms/grns",
        headers=context["headers"],
        json={"warehouse_guid": context["warehouse_guid"]},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _add_item(client: AsyncClient, context, grn_guid: str, **overrides):
    payload = {
        "grn_guid": grn_guid,
        "product_guid": context["widget_guid"],
        "quantity_received": 40,
    }
    payload.update(overrides)
    return await client.post("/api/nwms/grn-items", headers=context["headers"], json=payload)


@pytest.mark.asyncio
async def test_grn_number_is_server_generated_and_increments_per_tenant(
    client: AsyncClient, context
):
    """Numbering starts at GRN-10000 and climbs; a client-sent number is ignored."""
    first = await _create_grn(client, context)
    assert first["grn_number"] == "GRN-10000"
    assert first["doc_status"] == "DRAFT"

    second = await _create_grn(client, context)
    assert second["grn_number"] == "GRN-10001"

    ignored = await client.post(
        "/api/nwms/grns",
        headers=context["headers"],
        json={"warehouse_guid": context["warehouse_guid"], "grn_number": "GRN-99999"},
    )
    assert ignored.status_code == 201
    assert ignored.json()["grn_number"] == "GRN-10002"


@pytest.mark.asyncio
async def test_numbering_restarts_per_tenant(client: AsyncClient, context):
    """A fresh tenant's first GRN is 10000 even though another tenant has some."""
    await _create_grn(client, context)

    other = await client.post("/auth/setup-test-tenant")
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    other_warehouse = await client.post(
        "/api/nwms/warehouses",
        headers=other_headers,
        json={"name": "Other WH", "address": "9 Depot Way"},
    )
    response = await client.post(
        "/api/nwms/grns",
        headers=other_headers,
        json={"warehouse_guid": other_warehouse.json()["guid"]},
    )
    assert response.json()["grn_number"] == "GRN-10000"


@pytest.mark.asyncio
async def test_adding_an_item_creates_no_downstream_rows(
    client: AsyncClient, db_session: AsyncSession, context
):
    """Stock and work only appear at finalize time, never at line-entry time."""
    grn = await _create_grn(client, context)
    assert (await _add_item(client, context, grn["guid"])).status_code == 201

    inventory = await db_session.execute(select(Inventory))
    tasks = await db_session.execute(select(PutawayTask))
    assert list(inventory.scalars()) == []
    assert list(tasks.scalars()) == []


@pytest.mark.asyncio
async def test_finalize_generates_inventory_and_putaway_then_locks_the_doc(
    client: AsyncClient, db_session: AsyncSession, context
):
    grn = await _create_grn(client, context)
    await _add_item(client, context, grn["guid"], batch_number="B-1")

    response = await client.post(
        f"/api/nwms/grns/{grn['guid']}/finalize", headers=context["headers"]
    )
    assert response.status_code == 200, response.text
    assert response.json()["doc_status"] == "FINAL"

    inventory = list((await db_session.execute(select(Inventory))).scalars())
    assert len(inventory) == 1
    assert inventory[0].quantity_on_hand == 40
    assert inventory[0].layout_node_location_guid is None
    assert inventory[0].batch_guid is not None

    tasks = list((await db_session.execute(select(PutawayTask))).scalars())
    assert len(tasks) == 1
    assert tasks[0].source == "grn_item"
    assert tasks[0].status == "pending"
    assert tasks[0].inventory_guid == inventory[0].guid
    assert tasks[0].batch_guid == inventory[0].batch_guid

    # Finalizing twice is a conflict, not a second set of downstream rows.
    again = await client.post(
        f"/api/nwms/grns/{grn['guid']}/finalize", headers=context["headers"]
    )
    assert again.status_code == 409


@pytest.mark.asyncio
async def test_finalize_marks_pre_targeted_lines_as_allocated(
    client: AsyncClient, db_session: AsyncSession, context
):
    """A line with a target location skips the unallocated state."""
    from app.models.app_nwms_wh_floor_model import WhFloor
    from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
    from app.models.app_nwms_wh_layout_node_model import WhLayoutNode

    floor = WhFloor(
        tenant_guid=context["tenant_guid"],
        wh_guid=uuid.UUID(context["warehouse_guid"]),
        floor_code="GROUND",
    )
    db_session.add(floor)
    await db_session.flush()
    node = WhLayoutNode(
        tenant_guid=context["tenant_guid"],
        warehouse_guid=uuid.UUID(context["warehouse_guid"]),
        floor_guid=floor.guid,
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
        tenant_guid=context["tenant_guid"],
        layout_node_guid=node.guid,
        location_code="A-01-01-01",
        row_code="A",
        aisle_code="01",
        shelf_number=1,
        bin_number=1,
        qr_code_token="qr-1",
    )
    db_session.add(location)
    await db_session.commit()

    grn = await _create_grn(client, context)
    await _add_item(
        client, context, grn["guid"], target_location_guid=str(location.guid)
    )
    await client.post(f"/api/nwms/grns/{grn['guid']}/finalize", headers=context["headers"])

    tasks = list((await db_session.execute(select(PutawayTask))).scalars())
    assert tasks[0].status == "allocated"
    assert tasks[0].suggested_location_guid == location.guid


@pytest.mark.asyncio
async def test_finalized_grn_rejects_edits_deletes_and_new_lines(
    client: AsyncClient, context
):
    grn = await _create_grn(client, context)
    item = await _add_item(client, context, grn["guid"])
    item_guid = item.json()["guid"]
    await client.post(f"/api/nwms/grns/{grn['guid']}/finalize", headers=context["headers"])

    patched = await client.patch(
        f"/api/nwms/grns/{grn['guid']}",
        headers=context["headers"],
        json={"status": "completed"},
    )
    assert patched.status_code == 409

    deleted = await client.delete(
        f"/api/nwms/grns/{grn['guid']}", headers=context["headers"]
    )
    assert deleted.status_code == 409

    assert (await _add_item(client, context, grn["guid"])).status_code == 409

    item_patched = await client.patch(
        f"/api/nwms/grn-items/{item_guid}",
        headers=context["headers"],
        json={"quantity_stored": 5},
    )
    assert item_patched.status_code == 409

    item_deleted = await client.delete(
        f"/api/nwms/grn-items/{item_guid}", headers=context["headers"]
    )
    assert item_deleted.status_code == 409


@pytest.mark.asyncio
async def test_draft_grn_is_still_fully_editable(client: AsyncClient, context):
    """The FINAL guards must not lock down a Draft."""
    grn = await _create_grn(client, context)
    item = await _add_item(client, context, grn["guid"])
    item_guid = item.json()["guid"]

    patched = await client.patch(
        f"/api/nwms/grns/{grn['guid']}",
        headers=context["headers"],
        json={"status": "processing"},
    )
    assert patched.status_code == 200
    assert patched.json()["doc_status"] == "DRAFT"

    item_patched = await client.patch(
        f"/api/nwms/grn-items/{item_guid}",
        headers=context["headers"],
        json={"quantity_stored": 5},
    )
    assert item_patched.status_code == 200

    assert (
        await client.delete(f"/api/nwms/grn-items/{item_guid}", headers=context["headers"])
    ).status_code == 204
    assert (
        await client.delete(f"/api/nwms/grns/{grn['guid']}", headers=context["headers"])
    ).status_code == 204


@pytest.mark.asyncio
async def test_warehouse_locks_once_a_line_item_exists(client: AsyncClient, context):
    """Warehouse is immutable from the first line, even while still Draft."""
    other_warehouse = await client.post(
        "/api/nwms/warehouses",
        headers=context["headers"],
        json={"name": "Overflow WH", "address": "2 Depot Way"},
    )
    other_guid = other_warehouse.json()["guid"]

    grn = await _create_grn(client, context)

    # No lines yet — the warehouse can still move.
    moved = await client.patch(
        f"/api/nwms/grns/{grn['guid']}",
        headers=context["headers"],
        json={"warehouse_guid": other_guid},
    )
    assert moved.status_code == 200
    assert moved.json()["warehouse_guid"] == other_guid

    await _add_item(client, context, grn["guid"])

    locked = await client.patch(
        f"/api/nwms/grns/{grn['guid']}",
        headers=context["headers"],
        json={"warehouse_guid": context["warehouse_guid"]},
    )
    assert locked.status_code == 409

    # Re-sending the same warehouse is not a change, so it must still pass.
    unchanged = await client.patch(
        f"/api/nwms/grns/{grn['guid']}",
        headers=context["headers"],
        json={"warehouse_guid": other_guid, "status": "processing"},
    )
    assert unchanged.status_code == 200
    assert unchanged.json()["status"] == "processing"


@pytest.mark.asyncio
async def test_finalize_404s_for_an_unknown_grn(client: AsyncClient, context):
    response = await client.post(
        f"/api/nwms/grns/{uuid.uuid4()}/finalize", headers=context["headers"]
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_grn_items_list_filters_by_grn_and_paginates(client: AsyncClient, context):
    first = await _create_grn(client, context)
    second = await _create_grn(client, context)
    for _ in range(3):
        await _add_item(client, context, first["guid"])
    await _add_item(client, context, second["guid"])

    filtered = await client.get(
        f"/api/nwms/grn-items?grn_guid={first['guid']}&limit=25",
        headers=context["headers"],
    )
    assert filtered.status_code == 200
    assert len(filtered.json()) == 3
    assert {item["grn_guid"] for item in filtered.json()} == {first["guid"]}

    paged = await client.get(
        f"/api/nwms/grn-items?grn_guid={first['guid']}&skip=1&limit=1",
        headers=context["headers"],
    )
    assert len(paged.json()) == 1


@pytest.mark.asyncio
async def test_list_filters_by_search_doc_status_and_warehouse(client: AsyncClient, context):
    """The GRN tab's three toolbar filters each narrow the list server-side."""
    other_warehouse = await client.post(
        "/api/nwms/warehouses",
        headers=context["headers"],
        json={"name": "Second WH", "address": "3 Depot Way"},
    )
    first = await _create_grn(client, context)  # GRN-10000, stays DRAFT
    second = await _create_grn(client, context)  # GRN-10001, becomes FINAL
    third = await client.post(
        "/api/nwms/grns",
        headers=context["headers"],
        json={"warehouse_guid": other_warehouse.json()["guid"]},
    )
    await _add_item(client, context, second["guid"])
    await client.post(f"/api/nwms/grns/{second['guid']}/finalize", headers=context["headers"])

    async def numbers(query: str) -> set[str]:
        response = await client.get(f"/api/nwms/grns?{query}", headers=context["headers"])
        assert response.status_code == 200
        return {g["grn_number"] for g in response.json()}

    assert await numbers("doc_status=DRAFT") == {"GRN-10000", "GRN-10002"}
    assert await numbers("doc_status=FINAL") == {"GRN-10001"}
    assert await numbers(f"warehouse_guid={other_warehouse.json()['guid']}") == {"GRN-10002"}
    assert await numbers("search=10001") == {"GRN-10001"}
    # Search is a case-insensitive substring, not an exact match.
    assert await numbers("search=grn-1000") == {"GRN-10000", "GRN-10001", "GRN-10002"}
    assert await numbers("search=nothing-matches") == set()
    # Filters combine rather than replace each other.
    assert await numbers(f"doc_status=DRAFT&warehouse_guid={context['warehouse_guid']}") == {
        "GRN-10000"
    }
    assert third.status_code == 201
    assert first["grn_number"] == "GRN-10000"


@pytest.mark.asyncio
async def test_list_and_get_report_line_item_counts(client: AsyncClient, context):
    """The Items column needs a count without fetching every GRN's items."""
    empty = await _create_grn(client, context)
    populated = await _create_grn(client, context)
    for _ in range(3):
        await _add_item(client, context, populated["guid"])

    listed = await client.get("/api/nwms/grns", headers=context["headers"])
    counts = {g["grn_number"]: g["item_count"] for g in listed.json()}
    assert counts == {empty["grn_number"]: 0, populated["grn_number"]: 3}

    single = await client.get(f"/api/nwms/grns/{populated['guid']}", headers=context["headers"])
    assert single.json()["item_count"] == 3


@pytest.mark.asyncio
async def test_item_list_resolves_product_and_location_display_fields(
    client: AsyncClient, db_session: AsyncSession, context
):
    """Line rows carry SKU, product name and location code for the detail table."""
    from app.models.app_nwms_wh_floor_model import WhFloor
    from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
    from app.models.app_nwms_wh_layout_node_model import WhLayoutNode

    floor = WhFloor(
        tenant_guid=context["tenant_guid"],
        wh_guid=uuid.UUID(context["warehouse_guid"]),
        floor_code="GROUND",
    )
    db_session.add(floor)
    await db_session.flush()
    node = WhLayoutNode(
        tenant_guid=context["tenant_guid"],
        warehouse_guid=uuid.UUID(context["warehouse_guid"]),
        floor_guid=floor.guid,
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
        tenant_guid=context["tenant_guid"],
        layout_node_guid=node.guid,
        location_code="B-03-02-01",
        row_code="B",
        aisle_code="03",
        shelf_number=2,
        bin_number=1,
        qr_code_token="qr-display-1",
    )
    db_session.add(location)
    await db_session.commit()

    grn = await _create_grn(client, context)
    await _add_item(client, context, grn["guid"], target_location_guid=str(location.guid))
    await _add_item(client, context, grn["guid"])  # no target location

    response = await client.get(
        f"/api/nwms/grn-items?grn_guid={grn['guid']}&limit=25", headers=context["headers"]
    )
    assert response.status_code == 200
    rows = response.json()
    assert len(rows) == 2
    assert all(r["product_sku"] == "SKU-WIDGET" for r in rows)
    assert all(r["product_name"] == "Blue Widget" for r in rows)
    # The outer join must keep the un-located row, with a null code.
    assert sorted(r["location_code"] or "" for r in rows) == ["", "B-03-02-01"]


@pytest.mark.asyncio
async def test_draft_line_item_edit_covers_quantity_batch_and_expiry(
    client: AsyncClient, context
):
    """The shared Add/Edit form edits these three, so PATCH has to accept them."""
    grn = await _create_grn(client, context)
    item = await _add_item(client, context, grn["guid"], batch_number="B-OLD")

    response = await client.patch(
        f"/api/nwms/grn-items/{item.json()['guid']}",
        headers=context["headers"],
        json={
            "quantity_received": 99,
            "batch_number": "B-NEW",
            "expiration_date": "2028-03-01T00:00:00",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["quantity_received"] == 99
    assert body["batch_number"] == "B-NEW"
    assert body["expiration_date"].startswith("2028-03-01")

    # The check constraint still holds — a non-positive quantity is rejected.
    rejected = await client.patch(
        f"/api/nwms/grn-items/{item.json()['guid']}",
        headers=context["headers"],
        json={"quantity_received": 0},
    )
    assert rejected.status_code == 422
