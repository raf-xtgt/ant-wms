import logging
import uuid
from datetime import datetime

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_order_item_model import OrderItem
from app.models.app_nwms_order_model import Order
from app.models.app_nwms_picking_route_model import PickingRoute
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_wh_floor_model import WhFloor
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode


@pytest_asyncio.fixture
async def context(client: AsyncClient, db_session: AsyncSession):
    """A tenant with one warehouse, a floor of storage bins, two products and stock.

    Bins are created deliberately out of walk order so the route generator's
    row → aisle → shelf → bin sort is actually exercised.
    """
    setup = await client.post("/auth/setup-test-tenant")
    body = setup.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    tenant_guid = uuid.UUID(body["tenant"]["guid"])

    warehouse = await client.post(
        "/api/nwms/warehouses", headers=headers, json={"name": "Main WH", "address": "1 Depot Way"}
    )
    warehouse_guid = uuid.UUID(warehouse.json()["guid"])

    floor = WhFloor(wh_guid=warehouse_guid, tenant_guid=tenant_guid, floor_code="F1")
    db_session.add(floor)
    await db_session.flush()

    node = WhLayoutNode(
        tenant_guid=tenant_guid,
        warehouse_guid=warehouse_guid,
        floor_guid=floor.guid,
        running_number="100",
        category="storage",
        type="rack",
        name="Rack 1",
        x=0,
        y=0,
        w=4,
        h=2,
    )
    db_session.add(node)
    await db_session.flush()

    def _bin(code: str, row: str, aisle: str, shelf: int, bin_no: int) -> WhLayoutNodeLocation:
        return WhLayoutNodeLocation(
            tenant_guid=tenant_guid,
            layout_node_guid=node.guid,
            location_code=code,
            row_code=row,
            aisle_code=aisle,
            shelf_number=shelf,
            bin_number=bin_no,
            qr_code_token=f"qr_{code}",
        )

    far = _bin("B-02-01-01", "B", "02", 1, 1)
    near = _bin("A-01-01-02", "A", "01", 1, 2)
    nearest = _bin("A-01-01-01", "A", "01", 1, 1)
    db_session.add_all([far, near, nearest])

    widget = Product(tenant_guid=tenant_guid, sku="SKU-WIDGET", name="Blue Widget")
    gadget = Product(tenant_guid=tenant_guid, sku="SKU-GADGET", name="Red Gadget")
    orphan = Product(tenant_guid=tenant_guid, sku="SKU-ORPHAN", name="Unstocked Thing")
    db_session.add_all([widget, gadget, orphan])
    await db_session.flush()

    # Widget sits in two bins — the fuller one (far) must win over the nearer one.
    db_session.add_all(
        [
            Inventory(
                tenant_guid=tenant_guid,
                product_guid=widget.guid,
                layout_node_location_guid=far.guid,
                quantity_on_hand=500,
            ),
            Inventory(
                tenant_guid=tenant_guid,
                product_guid=widget.guid,
                layout_node_location_guid=near.guid,
                quantity_on_hand=5,
            ),
            Inventory(
                tenant_guid=tenant_guid,
                product_guid=gadget.guid,
                layout_node_location_guid=nearest.guid,
                quantity_on_hand=80,
            ),
            # Unlocated stock must not count as resolvable.
            Inventory(
                tenant_guid=tenant_guid,
                product_guid=orphan.guid,
                layout_node_location_guid=None,
                quantity_on_hand=999,
            ),
        ]
    )
    await db_session.commit()

    return {
        "headers": headers,
        "tenant_guid": tenant_guid,
        "warehouse_guid": str(warehouse_guid),
        "widget_guid": widget.guid,
        "gadget_guid": gadget.guid,
        "orphan_guid": orphan.guid,
        "far_guid": far.guid,
        "nearest_guid": nearest.guid,
        "db": db_session,
    }


async def _make_order(client: AsyncClient, context, lines: list[tuple[uuid.UUID, int]]) -> str:
    created = await client.post(
        "/api/nwms/orders",
        headers=context["headers"],
        json={"warehouse_guid": context["warehouse_guid"], "channel": "web"},
    )
    assert created.status_code == 201, created.text
    order_guid = created.json()["guid"]

    db: AsyncSession = context["db"]
    for product_guid, qty in lines:
        db.add(
            OrderItem(
                tenant_guid=context["tenant_guid"],
                order_guid=uuid.UUID(order_guid),
                product_guid=product_guid,
                quantity_requested=qty,
            )
        )
    await db.commit()
    return order_guid


async def _steps(client: AsyncClient, context, route_guid: str) -> list[dict]:
    r = await client.get(
        f"/api/nwms/picking-steps?route_guid={route_guid}", headers=context["headers"]
    )
    return r.json()


# --- 1. generate-picking-route ------------------------------------------------


@pytest.mark.asyncio
async def test_generate_route_orders_steps_by_location_and_moves_order_to_picking(
    client: AsyncClient, context
):
    order_guid = await _make_order(
        client, context, [(context["widget_guid"], 10), (context["gadget_guid"], 3)]
    )

    r = await client.post(
        f"/api/nwms/orders/{order_guid}/generate-picking-route", headers=context["headers"]
    )
    assert r.status_code == 201, r.text
    route = r.json()
    assert route["status"] == "generated"
    assert route["generation_method"] == "deterministic"

    steps = await _steps(client, context, route["guid"])
    assert [s["step_sequence"] for s in steps] == [1, 2]
    # Gadget is at A-01-01-01, widget's fullest bin is at B-02-01-01 — A sorts first.
    assert steps[0]["product_guid"] == str(context["gadget_guid"])
    assert steps[0]["location_guid"] == str(context["nearest_guid"])
    assert steps[0]["quantity_to_pick"] == 3
    assert steps[1]["product_guid"] == str(context["widget_guid"])
    assert steps[1]["location_guid"] == str(context["far_guid"])
    assert steps[1]["quantity_to_pick"] == 10
    assert all(s["status"] == "pending" and s["quantity_actually_picked"] == 0 for s in steps)

    order = await client.get(f"/api/nwms/orders/{order_guid}", headers=context["headers"])
    assert order.json()["status"] == "picking"


@pytest.mark.asyncio
async def test_generate_route_rejects_non_pending_order(client: AsyncClient, context):
    order_guid = await _make_order(client, context, [(context["gadget_guid"], 1)])
    first = await client.post(
        f"/api/nwms/orders/{order_guid}/generate-picking-route", headers=context["headers"]
    )
    assert first.status_code == 201

    second = await client.post(
        f"/api/nwms/orders/{order_guid}/generate-picking-route", headers=context["headers"]
    )
    assert second.status_code == 409
    assert "picking" in second.json()["detail"]


@pytest.mark.asyncio
async def test_generate_route_rejects_agentic(client: AsyncClient, context):
    order_guid = await _make_order(client, context, [(context["gadget_guid"], 1)])
    r = await client.post(
        f"/api/nwms/orders/{order_guid}/generate-picking-route",
        headers=context["headers"],
        json={"generation_method": "agentic"},
    )
    assert r.status_code == 501, r.text
    assert "not available yet" in r.json()["detail"]

    # The rejected attempt must leave the order untouched.
    order = await client.get(f"/api/nwms/orders/{order_guid}", headers=context["headers"])
    assert order.json()["status"] == "pending"


@pytest.mark.asyncio
async def test_generate_route_aborts_entirely_on_unresolvable_sku(
    client: AsyncClient, context
):
    order_guid = await _make_order(
        client, context, [(context["gadget_guid"], 2), (context["orphan_guid"], 1)]
    )

    r = await client.post(
        f"/api/nwms/orders/{order_guid}/generate-picking-route", headers=context["headers"]
    )
    assert r.status_code == 409, r.text
    assert "SKU-ORPHAN" in r.json()["detail"]
    assert "SKU-GADGET" not in r.json()["detail"]

    # Nothing partial: no route, and the order stays pending.
    db: AsyncSession = context["db"]
    routes = await db.execute(
        select(PickingRoute).where(PickingRoute.order_guid == uuid.UUID(order_guid))
    )
    assert routes.scalars().first() is None

    order = await client.get(f"/api/nwms/orders/{order_guid}", headers=context["headers"])
    assert order.json()["status"] == "pending"


@pytest.mark.asyncio
async def test_generate_route_rejects_order_with_no_lines(client: AsyncClient, context):
    order_guid = await _make_order(client, context, [])
    r = await client.post(
        f"/api/nwms/orders/{order_guid}/generate-picking-route", headers=context["headers"]
    )
    assert r.status_code == 409
    assert "no line items" in r.json()["detail"]


@pytest.mark.asyncio
async def test_generate_route_ignores_inventory_in_another_warehouse(
    client: AsyncClient, context, db_session: AsyncSession
):
    """Stock located in warehouse B must not resolve a line on a warehouse-A order."""
    other_wh = await client.post(
        "/api/nwms/warehouses", headers=context["headers"], json={"name": "WH B", "address": "2 X"}
    )
    other_wh_guid = uuid.UUID(other_wh.json()["guid"])

    floor = WhFloor(wh_guid=other_wh_guid, tenant_guid=context["tenant_guid"], floor_code="F1")
    db_session.add(floor)
    await db_session.flush()
    node = WhLayoutNode(
        tenant_guid=context["tenant_guid"],
        warehouse_guid=other_wh_guid,
        floor_guid=floor.guid,
        running_number="200",
        category="storage",
        type="rack",
        name="Rack B",
        x=0, y=0, w=2, h=2,
    )
    db_session.add(node)
    await db_session.flush()
    bin_b = WhLayoutNodeLocation(
        tenant_guid=context["tenant_guid"],
        layout_node_guid=node.guid,
        location_code="Z-99-01-01",
        row_code="Z",
        aisle_code="99",
        shelf_number=1,
        bin_number=1,
        qr_code_token="qr_z99",
    )
    db_session.add(bin_b)
    await db_session.flush()
    db_session.add(
        Inventory(
            tenant_guid=context["tenant_guid"],
            product_guid=context["orphan_guid"],
            layout_node_location_guid=bin_b.guid,
            quantity_on_hand=42,
        )
    )
    await db_session.commit()

    order_guid = await _make_order(client, context, [(context["orphan_guid"], 1)])
    r = await client.post(
        f"/api/nwms/orders/{order_guid}/generate-picking-route", headers=context["headers"]
    )
    assert r.status_code == 409
    assert "SKU-ORPHAN" in r.json()["detail"]


# --- 2. mark-picked -----------------------------------------------------------


@pytest.mark.asyncio
async def test_mark_picked_syncs_order_item_and_completes_route_on_last_step(
    client: AsyncClient, context
):
    order_guid = await _make_order(
        client, context, [(context["widget_guid"], 10), (context["gadget_guid"], 3)]
    )
    route = (
        await client.post(
            f"/api/nwms/orders/{order_guid}/generate-picking-route", headers=context["headers"]
        )
    ).json()
    steps = await _steps(client, context, route["guid"])

    first = await client.post(
        f"/api/nwms/picking-steps/{steps[0]['guid']}/mark-picked",
        headers=context["headers"],
        json={"quantity_actually_picked": 3},
    )
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "completed"
    assert first.json()["quantity_actually_picked"] == 3
    assert first.json()["route_completed"] is False

    # Short-pick the second line: 7 of 10.
    second = await client.post(
        f"/api/nwms/picking-steps/{steps[1]['guid']}/mark-picked",
        headers=context["headers"],
        json={"quantity_actually_picked": 7},
    )
    assert second.json()["route_completed"] is True
    # No stored "short" status — it stays 'completed'.
    assert second.json()["status"] == "completed"

    route_after = await client.get(
        f"/api/nwms/picking-routes/{route['guid']}", headers=context["headers"]
    )
    assert route_after.json()["status"] == "completed"

    db: AsyncSession = context["db"]
    db.expire_all()
    items = await db.execute(
        select(OrderItem).where(OrderItem.order_guid == uuid.UUID(order_guid))
    )
    picked = {item.product_guid: item.quantity_picked for item in items.scalars()}
    assert picked[context["gadget_guid"]] == 3
    assert picked[context["widget_guid"]] == 7


@pytest.mark.asyncio
async def test_mark_picked_rejects_already_completed_step(client: AsyncClient, context):
    order_guid = await _make_order(client, context, [(context["gadget_guid"], 3)])
    route = (
        await client.post(
            f"/api/nwms/orders/{order_guid}/generate-picking-route", headers=context["headers"]
        )
    ).json()
    step_guid = (await _steps(client, context, route["guid"]))[0]["guid"]

    ok = await client.post(
        f"/api/nwms/picking-steps/{step_guid}/mark-picked",
        headers=context["headers"],
        json={"quantity_actually_picked": 3},
    )
    assert ok.status_code == 200

    again = await client.post(
        f"/api/nwms/picking-steps/{step_guid}/mark-picked",
        headers=context["headers"],
        json={"quantity_actually_picked": 1},
    )
    assert again.status_code == 409
    assert "already completed" in again.json()["detail"]


# --- 3. discrepancy report ----------------------------------------------------


@pytest.mark.asyncio
async def test_discrepancy_report_reflects_shortages(client: AsyncClient, context):
    order_guid = await _make_order(
        client, context, [(context["widget_guid"], 10), (context["gadget_guid"], 3)]
    )
    route = (
        await client.post(
            f"/api/nwms/orders/{order_guid}/generate-picking-route", headers=context["headers"]
        )
    ).json()
    steps = await _steps(client, context, route["guid"])

    before = await client.get(
        f"/api/nwms/orders/{order_guid}/discrepancy-report", headers=context["headers"]
    )
    assert before.json()["has_shortages"] is True  # nothing picked yet

    for step, qty in zip(steps, [3, 7]):
        await client.post(
            f"/api/nwms/picking-steps/{step['guid']}/mark-picked",
            headers=context["headers"],
            json={"quantity_actually_picked": qty},
        )

    report = await client.get(
        f"/api/nwms/orders/{order_guid}/discrepancy-report", headers=context["headers"]
    )
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["has_shortages"] is True
    by_sku = {line["product_sku"]: line for line in body["items"]}
    assert by_sku["SKU-GADGET"]["product_name"] == "Red Gadget"
    assert by_sku["SKU-GADGET"]["delta"] == 0
    assert by_sku["SKU-WIDGET"]["quantity_requested"] == 10
    assert by_sku["SKU-WIDGET"]["quantity_picked"] == 7
    assert by_sku["SKU-WIDGET"]["delta"] == -3


@pytest.mark.asyncio
async def test_discrepancy_report_clean_when_fully_picked(client: AsyncClient, context):
    order_guid = await _make_order(client, context, [(context["gadget_guid"], 3)])
    route = (
        await client.post(
            f"/api/nwms/orders/{order_guid}/generate-picking-route", headers=context["headers"]
        )
    ).json()
    step_guid = (await _steps(client, context, route["guid"]))[0]["guid"]
    await client.post(
        f"/api/nwms/picking-steps/{step_guid}/mark-picked",
        headers=context["headers"],
        json={"quantity_actually_picked": 3},
    )

    body = (
        await client.get(
            f"/api/nwms/orders/{order_guid}/discrepancy-report", headers=context["headers"]
        )
    ).json()
    assert body["has_shortages"] is False
    assert body["items"][0]["delta"] == 0


# --- 4/5. guarded transitions -------------------------------------------------


@pytest.mark.asyncio
async def test_full_happy_path_pending_to_shipped(client: AsyncClient, context):
    order_guid = await _make_order(client, context, [(context["gadget_guid"], 3)])
    route = (
        await client.post(
            f"/api/nwms/orders/{order_guid}/generate-picking-route", headers=context["headers"]
        )
    ).json()
    step_guid = (await _steps(client, context, route["guid"]))[0]["guid"]
    await client.post(
        f"/api/nwms/picking-steps/{step_guid}/mark-picked",
        headers=context["headers"],
        json={"quantity_actually_picked": 3},
    )

    packed = await client.post(
        f"/api/nwms/orders/{order_guid}/confirm-packing", headers=context["headers"]
    )
    assert packed.status_code == 200, packed.text
    assert packed.json()["status"] == "packed"

    shipped = await client.post(
        f"/api/nwms/orders/{order_guid}/mark-shipped", headers=context["headers"]
    )
    assert shipped.status_code == 200, shipped.text
    assert shipped.json()["status"] == "shipped"


@pytest.mark.asyncio
async def test_confirm_packing_blocked_while_route_incomplete(client: AsyncClient, context):
    order_guid = await _make_order(
        client, context, [(context["widget_guid"], 10), (context["gadget_guid"], 3)]
    )
    route = (
        await client.post(
            f"/api/nwms/orders/{order_guid}/generate-picking-route", headers=context["headers"]
        )
    ).json()
    steps = await _steps(client, context, route["guid"])

    blocked = await client.post(
        f"/api/nwms/orders/{order_guid}/confirm-packing", headers=context["headers"]
    )
    assert blocked.status_code == 409
    assert "picking route" in blocked.json()["detail"]

    await client.post(
        f"/api/nwms/picking-steps/{steps[0]['guid']}/mark-picked",
        headers=context["headers"],
        json={"quantity_actually_picked": 3},
    )
    still_blocked = await client.post(
        f"/api/nwms/orders/{order_guid}/confirm-packing", headers=context["headers"]
    )
    assert still_blocked.status_code == 409


@pytest.mark.asyncio
async def test_confirm_packing_blocked_when_no_route_exists(client: AsyncClient, context):
    order_guid = await _make_order(client, context, [(context["gadget_guid"], 3)])
    r = await client.post(
        f"/api/nwms/orders/{order_guid}/confirm-packing", headers=context["headers"]
    )
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_mark_shipped_blocked_unless_packed(client: AsyncClient, context):
    order_guid = await _make_order(client, context, [(context["gadget_guid"], 3)])
    r = await client.post(
        f"/api/nwms/orders/{order_guid}/mark-shipped", headers=context["headers"]
    )
    assert r.status_code == 409
    assert "pending" in r.json()["detail"]


# --- 6. inventory decrement on shipment (FR-3.9.14) ---------------------------


async def _pick_pack_ship(client: AsyncClient, context, order_guid: str, picks: list[int]):
    """Drive a routed order all the way to shipped, returning the mark-shipped response."""
    route = (
        await client.post(
            f"/api/nwms/orders/{order_guid}/generate-picking-route", headers=context["headers"]
        )
    ).json()
    for step, qty in zip(await _steps(client, context, route["guid"]), picks):
        picked = await client.post(
            f"/api/nwms/picking-steps/{step['guid']}/mark-picked",
            headers=context["headers"],
            json={"quantity_actually_picked": qty},
        )
        assert picked.status_code == 200, picked.text

    packed = await client.post(
        f"/api/nwms/orders/{order_guid}/confirm-packing", headers=context["headers"]
    )
    assert packed.status_code == 200, packed.text

    return await client.post(
        f"/api/nwms/orders/{order_guid}/mark-shipped", headers=context["headers"]
    )


async def _on_hand(context, inventory_guids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Re-read specific inventory rows through the shared session, past its cache."""
    db: AsyncSession = context["db"]
    db.expire_all()
    result = await db.execute(select(Inventory).where(Inventory.guid.in_(inventory_guids)))
    return {row.guid: row.quantity_on_hand for row in result.scalars()}


async def _product_rollup(client: AsyncClient, context, product_guid: uuid.UUID) -> int:
    r = await client.get(f"/api/nwms/products/{product_guid}", headers=context["headers"])
    assert r.status_code == 200, r.text
    return r.json()["quantity_on_hand"]


async def _gadget_row(context) -> Inventory:
    db: AsyncSession = context["db"]
    result = await db.execute(
        select(Inventory).where(
            Inventory.product_guid == context["gadget_guid"],
            Inventory.layout_node_location_guid == context["nearest_guid"],
        )
    )
    return result.scalar_one()


@pytest.mark.asyncio
async def test_shipping_decrements_the_single_batch_at_the_picked_location(
    client: AsyncClient, context
):
    row = await _gadget_row(context)
    row_guid = row.guid
    assert row.quantity_on_hand == 80

    order_guid = await _make_order(client, context, [(context["gadget_guid"], 3)])
    shipped = await _pick_pack_ship(client, context, order_guid, [3])
    assert shipped.status_code == 200, shipped.text
    assert shipped.json()["status"] == "shipped"

    assert (await _on_hand(context, [row_guid]))[row_guid] == 77
    # The product-level figure is summed from inventory on read — no separate write.
    assert await _product_rollup(client, context, context["gadget_guid"]) == 77


@pytest.mark.asyncio
async def test_shipping_drains_batches_fifo_by_last_movement_date(
    client: AsyncClient, context
):
    """Two batches in one bin: the older one empties before the newer is touched."""
    db: AsyncSession = context["db"]

    older = await _gadget_row(context)
    older.quantity_on_hand = 4
    older.last_movement_date = datetime(2026, 1, 10)
    newer = Inventory(
        tenant_guid=context["tenant_guid"],
        product_guid=context["gadget_guid"],
        layout_node_location_guid=context["nearest_guid"],
        quantity_on_hand=50,
        last_movement_date=datetime(2026, 6, 1),
    )
    db.add(newer)
    await db.commit()
    older_guid, newer_guid = older.guid, newer.guid

    order_guid = await _make_order(client, context, [(context["gadget_guid"], 10)])
    shipped = await _pick_pack_ship(client, context, order_guid, [10])
    assert shipped.status_code == 200, shipped.text

    quantities = await _on_hand(context, [older_guid, newer_guid])
    assert quantities[older_guid] == 0  # drained first, all 4 units
    assert quantities[newer_guid] == 44  # absorbed the remaining 6
    assert await _product_rollup(client, context, context["gadget_guid"]) == 44


@pytest.mark.asyncio
async def test_shipping_floors_at_zero_and_warns_when_located_stock_is_short(
    client: AsyncClient, context, caplog
):
    """Picked more than the bin holds: log the shortfall, ship anyway, never go negative."""
    row_guid = (await _gadget_row(context)).guid

    order_guid = await _make_order(client, context, [(context["gadget_guid"], 100)])
    with caplog.at_level(logging.WARNING, logger="app.services.app_nwms_order_service"):
        shipped = await _pick_pack_ship(client, context, order_guid, [100])

    assert shipped.status_code == 200, shipped.text
    assert shipped.json()["status"] == "shipped"

    assert (await _on_hand(context, [row_guid]))[row_guid] == 0
    assert await _product_rollup(client, context, context["gadget_guid"]) == 0
    assert any(
        "could not be decremented" in record.getMessage()
        for record in caplog.records
        if record.levelno == logging.WARNING
    )


@pytest.mark.asyncio
async def test_shipping_an_order_that_was_never_routed_is_a_no_op(
    client: AsyncClient, context
):
    row_guid = (await _gadget_row(context)).guid
    order_guid = await _make_order(client, context, [(context["gadget_guid"], 3)])

    # The unguarded PATCH is the only way to reach packed without a picking route.
    patched = await client.patch(
        f"/api/nwms/orders/{order_guid}", headers=context["headers"], json={"status": "packed"}
    )
    assert patched.status_code == 200, patched.text

    shipped = await client.post(
        f"/api/nwms/orders/{order_guid}/mark-shipped", headers=context["headers"]
    )
    assert shipped.status_code == 200, shipped.text
    assert shipped.json()["status"] == "shipped"
    assert (await _on_hand(context, [row_guid]))[row_guid] == 80


# --- Explicitly preserved escape hatch ----------------------------------------


@pytest.mark.asyncio
async def test_generic_patch_remains_unguarded(client: AsyncClient, context):
    """PATCH /orders/{guid} is the intentional exception — no transition guard."""
    order_guid = await _make_order(client, context, [(context["gadget_guid"], 3)])

    # Straight from pending to shipped, skipping every guarded endpoint.
    jump = await client.patch(
        f"/api/nwms/orders/{order_guid}", headers=context["headers"], json={"status": "shipped"}
    )
    assert jump.status_code == 200
    assert jump.json()["status"] == "shipped"

    cancelled = await client.patch(
        f"/api/nwms/orders/{order_guid}", headers=context["headers"], json={"status": "cancelled"}
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"


@pytest.mark.asyncio
async def test_endpoints_are_tenant_scoped(client: AsyncClient, context):
    order_guid = await _make_order(client, context, [(context["gadget_guid"], 3)])
    other = await client.post("/auth/setup-test-tenant")
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}

    for path in ("generate-picking-route", "confirm-packing", "mark-shipped"):
        r = await client.post(f"/api/nwms/orders/{order_guid}/{path}", headers=other_headers)
        assert r.status_code == 404, path

    report = await client.get(
        f"/api/nwms/orders/{order_guid}/discrepancy-report", headers=other_headers
    )
    assert report.status_code == 404
