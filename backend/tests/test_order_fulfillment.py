import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient


@pytest_asyncio.fixture
async def context(client: AsyncClient):
    setup = await client.post("/auth/setup-test-tenant")
    body = setup.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    warehouse = await client.post(
        "/api/nwms/warehouses", headers=headers, json={"name": "Main WH", "address": "1 Depot Way"}
    )
    return {"headers": headers, "warehouse_guid": warehouse.json()["guid"]}


@pytest.mark.asyncio
async def test_order_number_autoincrements_from_10000(client: AsyncClient, context):
    numbers = []
    for _ in range(3):
        r = await client.post(
            "/api/nwms/orders",
            headers=context["headers"],
            json={"warehouse_guid": context["warehouse_guid"], "channel": "web"},
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["warehouse_guid"] == context["warehouse_guid"]
        numbers.append(body["order_number"])
    assert numbers == ["10000", "10001", "10002"]


@pytest.mark.asyncio
async def test_order_number_rejected_as_client_input(client: AsyncClient, context):
    r = await client.post(
        "/api/nwms/orders",
        headers=context["headers"],
        json={"warehouse_guid": context["warehouse_guid"], "order_number": "ZZZ"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["order_number"] == "10000"


@pytest.mark.asyncio
async def test_warehouse_guid_required(client: AsyncClient, context):
    r = await client.post("/api/nwms/orders", headers=context["headers"], json={"channel": "web"})
    assert r.status_code == 422, r.text


@pytest.mark.asyncio
async def test_order_numbering_is_tenant_scoped(client: AsyncClient, context):
    await client.post(
        "/api/nwms/orders",
        headers=context["headers"],
        json={"warehouse_guid": context["warehouse_guid"]},
    )
    other = await client.post("/auth/setup-test-tenant")
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    wh = await client.post(
        "/api/nwms/warehouses", headers=other_headers, json={"name": "Other WH", "address": "x"}
    )
    r = await client.post(
        "/api/nwms/orders",
        headers=other_headers,
        json={"warehouse_guid": wh.json()["guid"]},
    )
    assert r.json()["order_number"] == "10000"


@pytest.mark.parametrize("status", ["pending", "picking", "packed", "shipped", "cancelled"])
@pytest.mark.asyncio
async def test_update_accepts_new_status_values_unguarded(client: AsyncClient, context, status):
    created = await client.post(
        "/api/nwms/orders",
        headers=context["headers"],
        json={"warehouse_guid": context["warehouse_guid"]},
    )
    guid = created.json()["guid"]
    # No transition guard: any value jumps straight from pending.
    r = await client.patch(
        f"/api/nwms/orders/{guid}", headers=context["headers"], json={"status": status}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == status


@pytest.mark.asyncio
async def test_update_rejects_old_status_values(client: AsyncClient, context):
    created = await client.post(
        "/api/nwms/orders",
        headers=context["headers"],
        json={"warehouse_guid": context["warehouse_guid"]},
    )
    guid = created.json()["guid"]
    for stale in ("processing", "picked"):
        r = await client.patch(
            f"/api/nwms/orders/{guid}", headers=context["headers"], json={"status": stale}
        )
        assert r.status_code == 422, stale


@pytest.mark.asyncio
async def test_picking_route_generation_method(client: AsyncClient, context):
    order = await client.post(
        "/api/nwms/orders",
        headers=context["headers"],
        json={"warehouse_guid": context["warehouse_guid"]},
    )
    order_guid = order.json()["guid"]

    default = await client.post(
        "/api/nwms/picking-routes", headers=context["headers"], json={"order_guid": order_guid}
    )
    assert default.status_code == 201, default.text
    assert default.json()["generation_method"] == "deterministic"

    agentic = await client.post(
        "/api/nwms/picking-routes",
        headers=context["headers"],
        json={"order_guid": order_guid, "generation_method": "agentic"},
    )
    assert agentic.json()["generation_method"] == "agentic"

    bad = await client.post(
        "/api/nwms/picking-routes",
        headers=context["headers"],
        json={"order_guid": order_guid, "generation_method": "magic"},
    )
    assert bad.status_code == 422

    patched = await client.patch(
        f"/api/nwms/picking-routes/{default.json()['guid']}",
        headers=context["headers"],
        json={"generation_method": "agentic"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["generation_method"] == "agentic"


# --- Orders list view surface (search / channel filters, Items + Route columns) ---


@pytest.mark.asyncio
async def test_list_filters_by_search_and_channel(client: AsyncClient, context):
    async def make(channel: str) -> str:
        r = await client.post(
            "/api/nwms/orders",
            headers=context["headers"],
            json={"warehouse_guid": context["warehouse_guid"], "channel": channel},
        )
        return r.json()["order_number"]

    first = await make("Shopify")
    await make("Wholesale")
    await make("Shopify")

    shopify = await client.get("/api/nwms/orders?channel=Shopify", headers=context["headers"])
    assert {o["channel"] for o in shopify.json()} == {"Shopify"}
    assert len(shopify.json()) == 2

    hit = await client.get(
        f"/api/nwms/orders?search={first}", headers=context["headers"]
    )
    assert [o["order_number"] for o in hit.json()] == [first]

    combined = await client.get(
        f"/api/nwms/orders?search={first}&channel=Wholesale", headers=context["headers"]
    )
    assert combined.json() == []


@pytest.mark.asyncio
async def test_channels_endpoint_returns_distinct_values(client: AsyncClient, context):
    for channel in ("Shopify", "Wholesale", "Shopify"):
        await client.post(
            "/api/nwms/orders",
            headers=context["headers"],
            json={"warehouse_guid": context["warehouse_guid"], "channel": channel},
        )
    # A channel-less order must not contribute a null entry.
    await client.post(
        "/api/nwms/orders",
        headers=context["headers"],
        json={"warehouse_guid": context["warehouse_guid"]},
    )

    r = await client.get("/api/nwms/orders/channels", headers=context["headers"])
    assert r.status_code == 200, r.text
    assert r.json() == ["Shopify", "Wholesale"]


@pytest.mark.asyncio
async def test_list_carries_item_count_and_route_method(client: AsyncClient, context):
    created = await client.post(
        "/api/nwms/orders",
        headers=context["headers"],
        json={"warehouse_guid": context["warehouse_guid"]},
    )
    body = created.json()
    order_guid = body["guid"]
    assert body["item_count"] == 0
    assert body["route_generation_method"] is None

    await client.post(
        "/api/nwms/picking-routes",
        headers=context["headers"],
        json={"order_guid": order_guid, "generation_method": "deterministic"},
    )

    listed = (await client.get("/api/nwms/orders", headers=context["headers"])).json()
    row = next(o for o in listed if o["guid"] == order_guid)
    assert row["route_generation_method"] == "deterministic"

    detail = (
        await client.get(f"/api/nwms/orders/{order_guid}", headers=context["headers"])
    ).json()
    assert detail["route_generation_method"] == "deterministic"
