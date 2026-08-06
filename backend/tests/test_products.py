import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_order_item_model import OrderItem
from app.models.app_nwms_order_model import Order
from app.models.app_nwms_product_model import Product


@pytest_asyncio.fixture
async def context(client: AsyncClient, db_session: AsyncSession):
    """A tenant with one product per demand classification, plus a second
    trending-up SKU so the classification filter has something to narrow."""
    setup = await client.post("/auth/setup-test-tenant")
    assert setup.status_code == 201
    body = setup.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    tenant_guid = uuid.UUID(body["tenant"]["guid"])

    products = [
        Product(
            tenant_guid=tenant_guid,
            sku="SKU-HOT",
            name="Steel Water Bottle",
            category="Drinkware",
            demand_classification="trending-up",
        ),
        Product(
            tenant_guid=tenant_guid,
            sku="SKU-RISER",
            name="Yoga Mat Pro",
            category="Fitness",
            demand_classification="trending-up",
        ),
        Product(
            tenant_guid=tenant_guid,
            sku="SKU-FLAT",
            name="Bamboo Cutlery",
            category="Kitchen",
            demand_classification="stable-demand",
        ),
        Product(
            tenant_guid=tenant_guid,
            sku="SKU-COLD",
            name="Blue Cotton Tee",
            category="Apparel",
            demand_classification="declining-demand",
        ),
    ]
    db_session.add_all(products)
    await db_session.commit()

    return {"headers": headers, "tenant_guid": tenant_guid}


@pytest.mark.asyncio
async def test_list_without_classification_returns_every_product(
    client: AsyncClient, context
):
    response = await client.get("/api/nwms/products", headers=context["headers"])
    assert response.status_code == 200
    assert len(response.json()) == 4


@pytest.mark.asyncio
async def test_classification_filter_narrows_to_one_bucket(client: AsyncClient, context):
    response = await client.get(
        "/api/nwms/products?classification=trending-up", headers=context["headers"]
    )
    assert response.status_code == 200

    skus = sorted(p["sku"] for p in response.json())
    assert skus == ["SKU-HOT", "SKU-RISER"]
    assert {p["demand_classification"] for p in response.json()} == {"trending-up"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("classification", "expected_sku"),
    [("stable-demand", "SKU-FLAT"), ("declining-demand", "SKU-COLD")],
)
async def test_every_classification_in_the_vocabulary_is_filterable(
    client: AsyncClient, context, classification, expected_sku
):
    response = await client.get(
        f"/api/nwms/products?classification={classification}", headers=context["headers"]
    )
    assert response.status_code == 200
    assert [p["sku"] for p in response.json()] == [expected_sku]


@pytest.mark.asyncio
async def test_classification_composes_with_search(client: AsyncClient, context):
    """Both filters apply together rather than the later one replacing the earlier."""
    response = await client.get(
        "/api/nwms/products?classification=trending-up&search=yoga",
        headers=context["headers"],
    )
    assert response.status_code == 200
    assert [p["sku"] for p in response.json()] == ["SKU-RISER"]

    # A search that matches only a differently-classified product yields nothing.
    empty = await client.get(
        "/api/nwms/products?classification=trending-up&search=bamboo",
        headers=context["headers"],
    )
    assert empty.status_code == 200
    assert empty.json() == []


@pytest.mark.asyncio
async def test_classification_composes_with_category(client: AsyncClient, context):
    response = await client.get(
        "/api/nwms/products?classification=trending-up&category=Fitness",
        headers=context["headers"],
    )
    assert response.status_code == 200
    assert [p["sku"] for p in response.json()] == ["SKU-RISER"]


@pytest.mark.asyncio
async def test_unknown_classification_is_rejected(client: AsyncClient, context):
    """The filter is constrained to the agent's tag vocabulary, so a typo is a
    422 rather than a silently empty list."""
    response = await client.get(
        "/api/nwms/products?classification=trending", headers=context["headers"]
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_classification_filter_is_tenant_scoped(client: AsyncClient, context):
    other = await client.post("/auth/setup-test-tenant")
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}

    response = await client.get(
        "/api/nwms/products?classification=trending-up", headers=other_headers
    )
    assert response.status_code == 200
    assert response.json() == []


# --- GET /products/top-selling -------------------------------------------------


async def _ship(
    db_session: AsyncSession,
    tenant_guid: uuid.UUID,
    warehouse_guid: uuid.UUID,
    order_number: str,
    picks: list[tuple[Product, int]],
    order_status: str = "shipped",
) -> None:
    """Writes one order plus its line items straight through the ORM."""
    order = Order(
        tenant_guid=tenant_guid,
        warehouse_guid=warehouse_guid,
        order_number=order_number,
        status=order_status,
    )
    db_session.add(order)
    await db_session.flush()

    db_session.add_all(
        [
            OrderItem(
                tenant_guid=tenant_guid,
                order_guid=order.guid,
                product_guid=product.guid,
                quantity_requested=quantity,
                quantity_picked=quantity,
            )
            for product, quantity in picks
        ]
    )
    await db_session.commit()


@pytest_asyncio.fixture
async def sales_context(client: AsyncClient, db_session: AsyncSession):
    """A tenant whose three SKUs have deliberately different shipped volumes,
    spread across several orders so the winner is a genuine SUM rather than the
    single biggest line."""
    setup = await client.post("/auth/setup-test-tenant")
    assert setup.status_code == 201
    body = setup.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    tenant_guid = uuid.UUID(body["tenant"]["guid"])

    warehouse = await client.post(
        "/api/nwms/warehouses", headers=headers, json={"name": "Main WH", "address": "1 Depot Way"}
    )
    warehouse_guid = uuid.UUID(warehouse.json()["guid"])

    winner = Product(tenant_guid=tenant_guid, sku="SKU-TOP", name="Steel Water Bottle")
    runner_up = Product(tenant_guid=tenant_guid, sku="SKU-MID", name="Yoga Mat Pro")
    quiet = Product(tenant_guid=tenant_guid, sku="SKU-LOW", name="Bamboo Cutlery")
    db_session.add_all([winner, runner_up, quiet])
    await db_session.commit()

    # SKU-MID wins any single order; SKU-TOP only wins on the total (30 vs 25).
    await _ship(db_session, tenant_guid, warehouse_guid, "10000", [(winner, 10), (runner_up, 25)])
    await _ship(db_session, tenant_guid, warehouse_guid, "10001", [(winner, 20), (quiet, 3)])

    return {
        "headers": headers,
        "tenant_guid": tenant_guid,
        "warehouse_guid": warehouse_guid,
        "products": {"winner": winner, "runner_up": runner_up, "quiet": quiet},
    }


@pytest.mark.asyncio
async def test_top_selling_sums_across_orders(client: AsyncClient, sales_context):
    """The winner is the highest total, not the owner of the single biggest line."""
    response = await client.get("/api/nwms/products/top-selling", headers=sales_context["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["sku"] == "SKU-TOP"


@pytest.mark.asyncio
async def test_top_selling_ignores_unshipped_orders(
    client: AsyncClient, db_session: AsyncSession, sales_context
):
    """A huge pending order must not outrank a smaller shipped one — the signal
    is fulfilled volume, not ordered volume."""
    await _ship(
        db_session,
        sales_context["tenant_guid"],
        sales_context["warehouse_guid"],
        "10002",
        [(sales_context["products"]["quiet"], 500)],
        order_status="pending",
    )

    response = await client.get("/api/nwms/products/top-selling", headers=sales_context["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["sku"] == "SKU-TOP"


@pytest.mark.asyncio
async def test_top_selling_is_tenant_scoped(client: AsyncClient, sales_context):
    """Another tenant sees its own emptiness, not the neighbour's best seller."""
    other = await client.post("/auth/setup-test-tenant")
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}

    response = await client.get("/api/nwms/products/top-selling", headers=other_headers)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_top_selling_404s_before_anything_ships(client: AsyncClient, context):
    """A fresh tenant with products but no shipped orders gets a 404, not a
    200-with-null — the audit-trail bar treats this as its expected empty state."""
    response = await client.get("/api/nwms/products/top-selling", headers=context["headers"])
    assert response.status_code == 404
    assert response.json()["detail"] == "No shipped orders yet"


@pytest.mark.asyncio
async def test_top_selling_is_not_shadowed_by_the_guid_route(client: AsyncClient, sales_context):
    """"top-selling" must not be parsed as a product_guid, which would 422."""
    response = await client.get("/api/nwms/products/top-selling", headers=sales_context["headers"])
    assert response.status_code != 422
