import pytest
import uuid
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.app_nwms_warehouse_model import Warehouse
from app.models.app_nwms_wh_floor_model import WhFloor
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.schemas.user import SetupTestTenantResponse

@pytest.mark.asyncio
async def test_sync_layout_nodes_endpoint(client: AsyncClient, db_session: AsyncSession):
    # 1. Setup tenant, user, warehouse and floor
    onboard_res = await client.post("/auth/setup-test-tenant")
    assert onboard_res.status_code == 201
    onboard_data = onboard_res.json()
    token = onboard_data["access_token"]
    tenant_guid = onboard_data["tenant"]["guid"]

    headers = {"Authorization": f"Bearer {token}"}

    # 2. Create Warehouse
    wh_payload = {"name": "Test Warehouse", "address": "123 Test St"}
    wh_res = await client.post("/api/nwms/warehouses", json=wh_payload, headers=headers)
    assert wh_res.status_code == 201
    wh_data = wh_res.json()
    warehouse_guid = wh_data["guid"]

    # 3. Create Floor
    floor_payload = {"floor_code": "F1", "wh_guid": warehouse_guid, "grid_width": 60, "grid_height": 40}
    floor_res = await client.post("/api/nwms/wh-floors", json=floor_payload, headers=headers)
    assert floor_res.status_code == 201
    floor_data = floor_res.json()
    floor_guid = floor_data["guid"]

    # 4. Sync layout nodes (1 rack, 1 receiving zone)
    sync_payload = {
        "floor_guid": floor_guid,
        "warehouse_guid": warehouse_guid,
        "nodes": [
            {
                "category": "storage",
                "type": "rack",
                "name": "Rack A",
                "x": 10,
                "y": 10,
                "w": 8,
                "h": 3,
                "row_code": "B",
                "aisle_code": "04",
                "shelves_count": 2,
                "bins_per_shelf": 3
            },
            {
                "category": "zone",
                "type": "receiving",
                "name": "Receiving Staging",
                "x": 2,
                "y": 2,
                "w": 14,
                "h": 8
            }
        ]
    }

    sync_res = await client.post("/api/nwms/wh-layout-nodes/sync", json=sync_payload, headers=headers)
    assert sync_res.status_code == 200
    sync_data = sync_res.json()
    assert len(sync_data) == 2

    # Verify nodes in database
    result = await db_session.execute(
        select(WhLayoutNode).where(WhLayoutNode.floor_guid == uuid.UUID(floor_guid))
    )
    nodes = result.scalars().all()
    assert len(nodes) == 2

    rack_node = next(n for n in nodes if n.category == "storage")
    assert rack_node.name == "Rack A"
    assert rack_node.row_code == "B"
    assert rack_node.aisle_code == "04"
    assert rack_node.shelves_count == 2
    assert rack_node.bins_per_shelf == 3

    # Verify individual location slots generated for Rack A (2 shelves * 3 bins = 6 slots)
    result = await db_session.execute(
        select(WhLayoutNodeLocation).where(WhLayoutNodeLocation.layout_node_guid == rack_node.guid)
    )
    locations = result.scalars().all()
    assert len(locations) == 6

    # Verify a specific location code matches expectation
    location_codes = [loc.location_code for loc in locations]
    assert any(code.startswith("B-04-01-01") for code in location_codes)
    assert any(code.startswith("B-04-02-03") for code in location_codes)
    for loc in locations:
        assert loc.qr_code_token.startswith("qr_")
        assert len(loc.qr_code_token) > 10

    # 5. Run a secondary sync modifying layout (remove rack, only keep 1 custom zone)
    second_sync_payload = {
        "floor_guid": floor_guid,
        "warehouse_guid": warehouse_guid,
        "nodes": [
            {
                "category": "zone",
                "type": "custom",
                "name": "Custom Storage Zone",
                "x": 5,
                "y": 5,
                "w": 10,
                "h": 10
            }
        ]
    }

    second_sync_res = await client.post("/api/nwms/wh-layout-nodes/sync", json=second_sync_payload, headers=headers)
    assert second_sync_res.status_code == 200
    
    # Verify database nodes list is updated (old nodes and slots dropped)
    result = await db_session.execute(
        select(WhLayoutNode).where(WhLayoutNode.floor_guid == uuid.UUID(floor_guid))
    )
    current_nodes = result.scalars().all()
    assert len(current_nodes) == 1
    assert current_nodes[0].name == "Custom Storage Zone"

    # Verify no location slots remain since custom zone is not a storage category
    result = await db_session.execute(
        select(WhLayoutNodeLocation).where(WhLayoutNodeLocation.tenant_guid == uuid.UUID(tenant_guid))
    )
    current_locations = result.scalars().all()
    assert len(current_locations) == 0
