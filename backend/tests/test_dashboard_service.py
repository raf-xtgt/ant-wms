import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_data_import_job_model import DataImportJob
from app.models.app_nwms_grn_import_job_model import GrnImportJob
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_order_model import Order
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.models.app_nwms_shuffle_task_model import ShuffleTask
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode

SUMMARY_URL = "/api/nwms/dashboard/summary"

# The API serialises naive UTC timestamps, so compare against naive ones.
NOW = datetime.now(timezone.utc).replace(tzinfo=None)


@pytest_asyncio.fixture
async def context(client: AsyncClient, db_session: AsyncSession):
    """A tenant with a warehouse, floor, rack node and two locations — no products.

    Each test seeds only the rows its tile cares about, so a tile reading a
    number it shouldn't is a failure rather than a coincidence.
    """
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
    await db_session.commit()

    return {
        "headers": headers,
        "tenant_guid": tenant_guid,
        "warehouse_guid": warehouse_guid,
        "location_guids": [loc.guid for loc in locations],
    }


async def _add_product(
    db_session: AsyncSession,
    context,
    *,
    sku: str,
    unit_cost: float = 0.00,
    reorder_point: int = 10,
    last_analysis_date: datetime | None = None,
) -> Product:
    product = Product(
        tenant_guid=context["tenant_guid"],
        sku=sku,
        name=f"Product {sku}",
        unit_cost=unit_cost,
        reorder_point=reorder_point,
        last_analysis_date=last_analysis_date,
    )
    db_session.add(product)
    await db_session.commit()
    await db_session.refresh(product)
    return product


async def _add_inventory(
    db_session: AsyncSession, context, *, product: Product, quantity: int
) -> None:
    db_session.add(
        Inventory(
            tenant_guid=context["tenant_guid"],
            product_guid=product.guid,
            layout_node_location_guid=context["location_guids"][0],
            quantity_on_hand=quantity,
        )
    )
    await db_session.commit()


async def _add_order(db_session: AsyncSession, context, *, number: str, status: str) -> None:
    db_session.add(
        Order(
            tenant_guid=context["tenant_guid"],
            warehouse_guid=context["warehouse_guid"],
            order_number=number,
            status=status,
        )
    )
    await db_session.commit()


def _agents_by_key(payload: dict) -> dict[str, dict]:
    return {agent["key"]: agent for agent in payload["agents"]}


@pytest.mark.asyncio
async def test_empty_tenant_returns_zeros_and_never_active_agents(
    client: AsyncClient, context
):
    """A tenant that has done nothing is a valid summary, not an error."""
    response = await client.get(SUMMARY_URL, headers=context["headers"])
    assert response.status_code == 200

    data = response.json()
    assert data["inventory_health"] == {"total_skus": 0, "low_stock_count": 0}
    assert data["order_funnel"] == {"pending": 0, "picking": 0, "packed": 0, "shipped": 0}
    assert data["inventory_value"] == 0

    agents = _agents_by_key(data)
    assert list(agents) == [
        "data_engineer",
        "putaway_planner",
        "market_trend_analyst",
        "warehouse_optimization",
    ]
    assert all(agent["last_active"] is None for agent in agents.values())
    assert agents["data_engineer"]["headline"] == "No imports yet"
    assert agents["putaway_planner"]["headline"] == "No tasks awaiting placement"
    assert agents["market_trend_analyst"]["headline"] == "No SKUs classified yet"
    assert agents["warehouse_optimization"]["headline"] == "No reslot tasks pending"


@pytest.mark.asyncio
async def test_product_with_no_inventory_rows_counts_as_low_stock(
    client: AsyncClient, db_session: AsyncSession, context
):
    """The outer join is the whole point of this tile.

    A SKU with zero inventory rows is the most under-stocked thing in the
    warehouse; an inner join would drop it from both counts and quietly report
    the shelves as healthier than they are.
    """
    await _add_product(db_session, context, sku="SKU-NEVER-STOCKED", reorder_point=10)

    stocked = await _add_product(db_session, context, sku="SKU-HEALTHY", reorder_point=10)
    await _add_inventory(db_session, context, product=stocked, quantity=25)

    # Exactly at the reorder point is not below it.
    at_threshold = await _add_product(db_session, context, sku="SKU-AT-POINT", reorder_point=10)
    await _add_inventory(db_session, context, product=at_threshold, quantity=10)

    # Quantity is summed across rows before the comparison: 4 + 3 = 7 < 10.
    split = await _add_product(db_session, context, sku="SKU-SPLIT", reorder_point=10)
    await _add_inventory(db_session, context, product=split, quantity=4)
    await _add_inventory(db_session, context, product=split, quantity=3)

    response = await client.get(SUMMARY_URL, headers=context["headers"])
    assert response.status_code == 200
    assert response.json()["inventory_health"] == {"total_skus": 4, "low_stock_count": 2}


@pytest.mark.asyncio
async def test_cancelled_orders_land_in_no_funnel_bucket(
    client: AsyncClient, db_session: AsyncSession, context
):
    for index, status in enumerate(
        ("pending", "pending", "picking", "packed", "shipped", "shipped", "cancelled")
    ):
        await _add_order(db_session, context, number=f"ORD-{index}", status=status)

    response = await client.get(SUMMARY_URL, headers=context["headers"])
    assert response.status_code == 200
    assert response.json()["order_funnel"] == {
        "pending": 2,
        "picking": 1,
        "packed": 1,
        "shipped": 2,
    }


@pytest.mark.asyncio
async def test_summary_reports_every_category_for_a_populated_tenant(
    client: AsyncClient, db_session: AsyncSession, context
):
    widget = await _add_product(
        db_session,
        context,
        sku="SKU-WIDGET",
        unit_cost=2.50,
        reorder_point=5,
        last_analysis_date=NOW - timedelta(hours=3),
    )
    gadget = await _add_product(db_session, context, sku="SKU-GADGET", unit_cost=10.00)
    await _add_inventory(db_session, context, product=widget, quantity=20)  # 50.00
    await _add_inventory(db_session, context, product=gadget, quantity=3)  # 30.00

    await _add_order(db_session, context, number="ORD-1", status="pending")
    await _add_order(db_session, context, number="ORD-2", status="shipped")

    # The Data Engineer's activity spans both import tables, and the GRN job is
    # the newer of the two — so a summary that only looked at data import jobs
    # would report the wrong time here.
    data_import_at = NOW - timedelta(days=2)
    grn_import_at = NOW - timedelta(hours=6)
    db_session.add(
        DataImportJob(
            tenant_guid=context["tenant_guid"],
            filename="inventory.csv",
            created_date=data_import_at,
        )
    )
    db_session.add(
        GrnImportJob(
            tenant_guid=context["tenant_guid"],
            warehouse_guid=context["warehouse_guid"],
            filename="grn.csv",
            created_date=grn_import_at,
        )
    )

    stored_at = NOW - timedelta(hours=1)
    db_session.add(
        PutawayTask(
            tenant_guid=context["tenant_guid"],
            warehouse_guid=context["warehouse_guid"],
            product_guid=widget.guid,
            source="inventory_upload",
            quantity=20,
            confirmed_location_guid=context["location_guids"][0],
            status="stored",
            updated_date=stored_at,
        )
    )
    db_session.add(
        PutawayTask(
            tenant_guid=context["tenant_guid"],
            warehouse_guid=context["warehouse_guid"],
            product_guid=gadget.guid,
            source="grn_item",
            quantity=3,
            status="pending",
        )
    )

    shuffle_at = NOW - timedelta(minutes=30)
    db_session.add(
        ShuffleTask(
            tenant_guid=context["tenant_guid"],
            warehouse_guid=context["warehouse_guid"],
            product_guid=widget.guid,
            from_location_guid=context["location_guids"][0],
            to_location_guid=context["location_guids"][1],
            quantity=20,
            status="pending",
            created_date=shuffle_at,
        )
    )
    await db_session.commit()

    response = await client.get(SUMMARY_URL, headers=context["headers"])
    assert response.status_code == 200
    data = response.json()

    assert data["inventory_health"] == {"total_skus": 2, "low_stock_count": 1}
    assert data["order_funnel"] == {"pending": 1, "picking": 0, "packed": 0, "shipped": 1}
    assert data["inventory_value"] == pytest.approx(80.00)

    agents = _agents_by_key(data)
    assert agents["data_engineer"]["headline"] == "2 imports completed"
    assert agents["data_engineer"]["last_active"] == grn_import_at.isoformat()
    assert agents["putaway_planner"]["headline"] == "1 task awaiting placement"
    assert agents["putaway_planner"]["last_active"] == stored_at.isoformat()
    assert agents["market_trend_analyst"]["headline"] == "1 SKU classified"
    assert agents["market_trend_analyst"]["last_active"] == (
        NOW - timedelta(hours=3)
    ).isoformat()
    assert agents["warehouse_optimization"]["headline"] == "1 reslot task pending"
    assert agents["warehouse_optimization"]["last_active"] == shuffle_at.isoformat()

    # Display names stay in step with the audit trail's.
    assert agents["data_engineer"]["name"] == "Data Engineer AI Agent"
    assert agents["warehouse_optimization"]["name"] == "Warehouse Optimization AI Agent"


@pytest.mark.asyncio
async def test_summary_is_tenant_scoped(
    client: AsyncClient, db_session: AsyncSession, context
):
    """Another tenant's rows never reach any tile."""
    product = await _add_product(db_session, context, sku="SKU-WIDGET", unit_cost=5.00)
    await _add_inventory(db_session, context, product=product, quantity=10)
    await _add_order(db_session, context, number="ORD-1", status="pending")
    db_session.add(
        DataImportJob(tenant_guid=context["tenant_guid"], filename="inventory.csv")
    )
    await db_session.commit()

    other = await client.post("/auth/setup-test-tenant")
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}

    response = await client.get(SUMMARY_URL, headers=other_headers)
    assert response.status_code == 200

    data = response.json()
    assert data["inventory_health"] == {"total_skus": 0, "low_stock_count": 0}
    assert data["order_funnel"] == {"pending": 0, "picking": 0, "packed": 0, "shipped": 0}
    assert data["inventory_value"] == 0
    assert all(agent["last_active"] is None for agent in data["agents"])


@pytest.mark.asyncio
async def test_summary_requires_authentication(client: AsyncClient):
    response = await client.get(SUMMARY_URL)
    assert response.status_code == 401
