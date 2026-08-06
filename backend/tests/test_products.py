import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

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
