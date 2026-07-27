import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode


@pytest_asyncio.fixture
async def context(client: AsyncClient, db_session: AsyncSession):
    """A warehouse/floor with a rack node and a shuttle_rack node, one location each."""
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

    nodes = {}
    locations = {}
    for index, (node_type, running_number, loc_running_number) in enumerate(
        (("rack", "102", "1000"), ("shuttle_rack", "103", "1001"))
    ):
        node = WhLayoutNode(
            tenant_guid=tenant_guid,
            warehouse_guid=warehouse_guid,
            floor_guid=floor_guid,
            category="storage",
            type=node_type,
            name=f"N{index}",
            running_number=running_number,
            x=index,
            y=0,
            w=1,
            h=1,
        )
        db_session.add(node)
        await db_session.flush()

        location = WhLayoutNodeLocation(
            tenant_guid=tenant_guid,
            layout_node_guid=node.guid,
            location_code=f"A-01-01-01-{running_number}-{loc_running_number}",
            row_code="A",
            aisle_code="01",
            shelf_number=1,
            bin_number=1,
            qr_code_token=f"qr-{running_number}",
            node_running_number=running_number,
            running_number=loc_running_number,
            status="active",
        )
        db_session.add(location)
        await db_session.flush()
        nodes[node_type] = node
        locations[node_type] = location

    await db_session.commit()

    return {
        "headers": headers,
        "tenant_guid": tenant_guid,
        "warehouse_guid": warehouse_guid,
        "floor_guid": floor_guid,
        "nodes": nodes,
        "locations": locations,
    }


@pytest.mark.asyncio
async def test_list_builds_the_verbose_label(client: AsyncClient, context):
    """The label mirrors the field layout location_code is built from."""
    response = await client.get(
        f"/api/nwms/wh-layout-node-locations?layout_node_guid={context['nodes']['rack'].guid}",
        headers=context["headers"],
    )
    assert response.status_code == 200

    item = response.json()[0]
    assert item["node_type"] == "rack"
    assert item["display_label"] == (
        "Row A - Aisle 01 - Shelf 01 - Rack 102 - Slot 1000 | A-01-01-01-102-1000"
    )


@pytest.mark.asyncio
async def test_underscored_node_type_becomes_title_case_words(client: AsyncClient, context):
    """'shuttle_rack' reads as 'Shuttle Rack', not 'shuttle_rack'."""
    response = await client.get(
        f"/api/nwms/wh-layout-node-locations?layout_node_guid={context['nodes']['shuttle_rack'].guid}",
        headers=context["headers"],
    )
    assert response.status_code == 200

    item = response.json()[0]
    assert item["node_type"] == "shuttle_rack"
    assert item["display_label"] == (
        "Row A - Aisle 01 - Shelf 01 - Shuttle Rack 103 - Slot 1001 | A-01-01-01-103-1001"
    )


@pytest.mark.asyncio
async def test_list_still_filters_by_warehouse_and_floor(client: AsyncClient, context):
    """The now-unconditional node join must not disturb the existing filters."""
    both = await client.get(
        f"/api/nwms/wh-layout-node-locations?warehouse_guid={context['warehouse_guid']}",
        headers=context["headers"],
    )
    assert both.status_code == 200
    assert len(both.json()) == 2

    by_floor = await client.get(
        f"/api/nwms/wh-layout-node-locations?floor_guid={context['floor_guid']}",
        headers=context["headers"],
    )
    assert len(by_floor.json()) == 2

    other_warehouse = await client.post(
        "/api/nwms/warehouses",
        headers=context["headers"],
        json={"name": "Overflow WH", "address": "2 Depot Way"},
    )
    empty = await client.get(
        f"/api/nwms/wh-layout-node-locations?warehouse_guid={other_warehouse.json()['guid']}",
        headers=context["headers"],
    )
    assert empty.json() == []


@pytest.mark.asyncio
async def test_search_still_matches_the_raw_location_code(client: AsyncClient, context):
    """Search is unchanged by the label — it still targets location_code."""
    response = await client.get(
        "/api/nwms/wh-layout-node-locations?search=103-1001", headers=context["headers"]
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["location_code"] == "A-01-01-01-103-1001"


@pytest.mark.asyncio
async def test_get_by_guid_carries_the_label(client: AsyncClient, context):
    """The single-fetch endpoint must not 500 on the new required fields."""
    location = context["locations"]["rack"]
    response = await client.get(
        f"/api/nwms/wh-layout-node-locations/{location.guid}", headers=context["headers"]
    )
    assert response.status_code == 200

    body = response.json()
    assert body["node_type"] == "rack"
    assert body["display_label"].endswith("| A-01-01-01-102-1000")


@pytest.mark.asyncio
async def test_create_carries_the_label(client: AsyncClient, context):
    response = await client.post(
        "/api/nwms/wh-layout-node-locations",
        headers=context["headers"],
        json={
            "layout_node_guid": str(context["nodes"]["rack"].guid),
            "location_code": "A-01-02-01-102-1002",
            "row_code": "A",
            "aisle_code": "01",
            "shelf_number": 2,
            "bin_number": 1,
            "qr_code_token": "qr-new",
        },
    )
    assert response.status_code == 201

    body = response.json()
    assert body["node_type"] == "rack"
    assert body["display_label"] == (
        "Row A - Aisle 01 - Shelf 02 - Rack None - Slot None | A-01-02-01-102-1002"
    )


@pytest.mark.asyncio
async def test_update_rebuilds_the_label_from_the_new_code(client: AsyncClient, context):
    """A changed location_code must be reflected in the label, not left stale."""
    location = context["locations"]["rack"]
    response = await client.patch(
        f"/api/nwms/wh-layout-node-locations/{location.guid}",
        headers=context["headers"],
        json={"location_code": "Z-09-01-01-102-1000"},
    )
    assert response.status_code == 200

    body = response.json()
    assert body["node_type"] == "rack"
    assert body["display_label"].endswith("| Z-09-01-01-102-1000")
