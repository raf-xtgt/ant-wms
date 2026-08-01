"""End-to-end check of the Putaway Planner Agent's definition of done.

Like verify_data_engineer_agent.py, this uses the real DataHub instance, the real
Vertex AI model, and the real Supabase database. Run from the backend directory::

    python -m app.scripts.verify_putaway_planner_agent

What it proves (agent_specifications.md §4, "Definition of done"):

  Create two pending putaway tasks for the same warehouse: one for a product
  tagged `trending-up`, one for a product tagged `declining-demand`. Run the agent
  and confirm the `trending-up` product's suggested location has a demonstrably
  lower pick-path-cost (closer to shipping) than the `declining-demand` product's.

Since Market Trend Analyst doesn't exist yet, this script applies the demand tags
itself as test setup — writing them directly via the DataHub client. This is
legitimate: tags are a shared taxonomy contract, not something only Market Trend
Analyst's code path may write.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import sys
import uuid

from httpx import ASGITransport, AsyncClient

from app.agents.datahub_client import build_client, sku_dataset_urn
from app.config import settings


def rule(text: str = "") -> None:
    print()
    print("=" * 78)
    if text:
        print(text)
        print("=" * 78)


def _tag_sku_in_datahub(client, tenant_guid: str, sku: str, tag_name: str) -> None:
    """Apply a demand-classification tag to a SKU's per-product DataHub entity.

    This simulates what the Market Trend Analyst would do. Creates the entity
    if it doesn't exist (upsert), then adds the tag.
    """
    from datahub.metadata.urns import TagUrn
    from datahub.sdk.dataset import Dataset

    from app.agents.datahub_client import (
        ACTOR_TREND_ANALYST,
        DOMAIN_INVENTORY,
        ENV,
        OWNERSHIP_TYPE_AI_AGENT,
        SKU_PLATFORM,
    )

    urn = sku_dataset_urn(tenant_guid, sku)

    # Ensure the entity exists with basic metadata
    dataset = Dataset(
        platform=SKU_PLATFORM,
        name=f"{tenant_guid}.{sku}",
        env=ENV,
        display_name=f"SKU: {sku}",
        description=f"Per-SKU entity for demand classification tagging. Tenant: {tenant_guid}",
        subtype="SKU",
        domain=DOMAIN_INVENTORY,
        owners=[(ACTOR_TREND_ANALYST, OWNERSHIP_TYPE_AI_AGENT)],
        tags=[TagUrn(tag_name)],
    )
    client.entities.upsert(dataset)
    print(f"  Tagged {sku} with '{tag_name}' at {urn}")


async def main() -> int:
    from app.main import create_app

    print("Ant WMS — Putaway Planner Agent, end-to-end verification")
    print(f"DataHub:  {settings.datahub_gms_url}")
    print(f"Model:    gemini-2.5-flash on Vertex AI "
          f"(project {os.environ.get('GOOGLE_CLOUD_PROJECT', '?')}, "
          f"{os.environ.get('GOOGLE_CLOUD_LOCATION', '?')})")

    dh_client = build_client()
    dh_client.test_connection()
    print("DataHub connection OK")

    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://verify"
    ) as client:
        # -- Setup: tenant, warehouse, floor, layout -------------------------
        rule("SETUP — tenant, warehouse, floor layout, products, putaway tasks")

        setup = await client.post("/auth/setup-test-tenant", timeout=120.0)
        setup.raise_for_status()
        payload = setup.json()
        tenant_guid = payload["tenant"]["guid"]
        headers = {"Authorization": f"Bearer {payload['access_token']}"}
        print(f"  tenant: {tenant_guid}")

        warehouse = await client.post(
            "/api/nwms/warehouses",
            json={"name": "Putaway Planner Verification WH"},
            headers=headers,
            timeout=120.0,
        )
        warehouse.raise_for_status()
        warehouse_guid = warehouse.json()["guid"]
        print(f"  warehouse: {warehouse_guid}")

        floor = await client.post(
            "/api/nwms/wh-floors",
            json={"floor_code": "F1", "wh_guid": warehouse_guid},
            headers=headers,
            timeout=120.0,
        )
        floor.raise_for_status()
        floor_guid = floor.json()["guid"]

        # Create layout nodes: shipping zone at (1,1), racks at various distances
        # Rack CLOSE at (3, 2) — close to shipping
        # Rack MID at (8, 5) — medium distance
        # Rack FAR at (15, 12) — far from shipping
        nodes_payload = [
            {
                "warehouse_guid": warehouse_guid,
                "floor_guid": floor_guid,
                "category": "zone",
                "type": "shipping",
                "name": "Shipping Dock",
                "x": 1, "y": 1, "w": 3, "h": 2,
            },
            {
                "warehouse_guid": warehouse_guid,
                "floor_guid": floor_guid,
                "category": "storage",
                "type": "rack",
                "name": "Rack Close",
                "x": 3, "y": 2, "w": 1, "h": 1,
                "row_code": "A", "aisle_code": "01",
                "shelves_count": 2, "bins_per_shelf": 2,
            },
            {
                "warehouse_guid": warehouse_guid,
                "floor_guid": floor_guid,
                "category": "storage",
                "type": "rack",
                "name": "Rack Mid",
                "x": 8, "y": 5, "w": 1, "h": 1,
                "row_code": "B", "aisle_code": "01",
                "shelves_count": 2, "bins_per_shelf": 2,
            },
            {
                "warehouse_guid": warehouse_guid,
                "floor_guid": floor_guid,
                "category": "storage",
                "type": "rack",
                "name": "Rack Far",
                "x": 15, "y": 12, "w": 1, "h": 1,
                "row_code": "C", "aisle_code": "01",
                "shelves_count": 2, "bins_per_shelf": 2,
            },
        ]

        node_guids = []
        for node in nodes_payload:
            resp = await client.post(
                "/api/nwms/wh-layout-nodes",
                json=node,
                headers=headers,
                timeout=120.0,
            )
            resp.raise_for_status()
            node_guids.append(resp.json()["guid"])
            print(f"  node: {node['name']} at ({node['x']},{node['y']}) -> {resp.json()['guid']}")

        shipping_guid, rack_close_guid, rack_mid_guid, rack_far_guid = node_guids

        # Create locations for each storage rack (the endpoint doesn't auto-generate them)
        import uuid as uuid_mod
        for rack_name, rack_guid, row, aisle in [
            ("Close", rack_close_guid, "A", "01"),
            ("Mid", rack_mid_guid, "B", "01"),
            ("Far", rack_far_guid, "C", "01"),
        ]:
            loc_code = f"{row}-{aisle}-01-01"
            loc_resp = await client.post(
                "/api/nwms/wh-layout-node-locations",
                json={
                    "layout_node_guid": rack_guid,
                    "location_code": loc_code,
                    "row_code": row,
                    "aisle_code": aisle,
                    "shelf_number": 1,
                    "bin_number": 1,
                    "qr_code_token": f"qr-verify-{uuid_mod.uuid4()}",
                },
                headers=headers,
                timeout=120.0,
            )
            loc_resp.raise_for_status()
            print(f"  location: {loc_code} on Rack {rack_name} -> {loc_resp.json()['guid']}")

        # Reload all locations
        locs_resp = await client.get(
            "/api/nwms/wh-layout-node-locations",
            params={"warehouse_guid": warehouse_guid, "limit": 100},
            headers=headers,
            timeout=120.0,
        )
        locs_resp.raise_for_status()
        all_locations = locs_resp.json()
        print(f"  {len(all_locations)} storage locations total")

        # Compute expected distances
        shipping_x, shipping_y = 1, 1
        dist_close = math.sqrt((3 - shipping_x) ** 2 + (2 - shipping_y) ** 2)
        dist_mid = math.sqrt((8 - shipping_x) ** 2 + (5 - shipping_y) ** 2)
        dist_far = math.sqrt((15 - shipping_x) ** 2 + (12 - shipping_y) ** 2)
        print(f"\n  Expected pick-path-costs:")
        print(f"    Rack Close (3,2): {dist_close:.2f}")
        print(f"    Rack Mid   (8,5): {dist_mid:.2f}")
        print(f"    Rack Far  (15,12): {dist_far:.2f}")

        # -- Create products -------------------------------------------------
        product_hot = await client.post(
            "/api/nwms/products",
            json={"sku": "HOT-WIDGET", "name": "Hot Widget (trending-up)"},
            headers=headers,
            timeout=120.0,
        )
        product_hot.raise_for_status()
        hot_guid = product_hot.json()["guid"]
        hot_sku = product_hot.json()["sku"]

        product_cold = await client.post(
            "/api/nwms/products",
            json={"sku": "COLD-WIDGET", "name": "Cold Widget (declining-demand)"},
            headers=headers,
            timeout=120.0,
        )
        product_cold.raise_for_status()
        cold_guid = product_cold.json()["guid"]
        cold_sku = product_cold.json()["sku"]

        print(f"\n  Products:")
        print(f"    HOT-WIDGET  ({hot_guid}) — will be tagged trending-up")
        print(f"    COLD-WIDGET ({cold_guid}) — will be tagged declining-demand")

        # -- Tag products in DataHub ------------------------------------------
        rule("DATAHUB SETUP — applying demand tags (simulating Market Trend Analyst)")

        _tag_sku_in_datahub(dh_client, tenant_guid, hot_sku, "trending-up")
        _tag_sku_in_datahub(dh_client, tenant_guid, cold_sku, "declining-demand")

        # -- Create pending putaway tasks -------------------------------------
        rule("CREATING PUTAWAY TASKS")

        task_hot = await client.post(
            "/api/nwms/putaway-tasks",
            json={
                "warehouse_guid": warehouse_guid,
                "product_guid": hot_guid,
                "source": "inventory_upload",
                "quantity": 50,
            },
            headers=headers,
            timeout=120.0,
        )
        task_hot.raise_for_status()
        hot_task_guid = task_hot.json()["guid"]
        print(f"  HOT task: {hot_task_guid} (pending)")

        task_cold = await client.post(
            "/api/nwms/putaway-tasks",
            json={
                "warehouse_guid": warehouse_guid,
                "product_guid": cold_guid,
                "source": "inventory_upload",
                "quantity": 30,
            },
            headers=headers,
            timeout=120.0,
        )
        task_cold.raise_for_status()
        cold_task_guid = task_cold.json()["guid"]
        print(f"  COLD task: {cold_task_guid} (pending)")

        # -- Run the agent on both tasks --------------------------------------
        rule("RUNNING PUTAWAY PLANNER AGENT (gemini-2.5-flash + DataHub tag read)")

        print("\n--- HOT-WIDGET (trending-up) ...")
        hot_result = await client.post(
            f"/api/nwms/putaway-tasks/{hot_task_guid}/suggest-location",
            headers=headers,
            timeout=300.0,
        )
        if hot_result.status_code != 200:
            print(f"  FAILED {hot_result.status_code}: {hot_result.text}")
            return 1
        hot_data = hot_result.json()
        print(f"  Suggested: {hot_data.get('suggested_location_code', hot_data['suggested_location_guid'])}")
        print(f"  Confidence: {hot_data['ai_confidence']:.1f}%")
        print(f"  Rationale: {hot_data['ai_allocation_rationale']}")

        print("\n--- COLD-WIDGET (declining-demand) ...")
        cold_result = await client.post(
            f"/api/nwms/putaway-tasks/{cold_task_guid}/suggest-location",
            headers=headers,
            timeout=300.0,
        )
        if cold_result.status_code != 200:
            print(f"  FAILED {cold_result.status_code}: {cold_result.text}")
            return 1
        cold_data = cold_result.json()
        print(f"  Suggested: {cold_data.get('suggested_location_code', cold_data['suggested_location_guid'])}")
        print(f"  Confidence: {cold_data['ai_confidence']:.1f}%")
        print(f"  Rationale: {cold_data['ai_allocation_rationale']}")

        # -- Resolve the actual pick-path-cost of each suggestion -------------
        rule("RESOLVING PICK-PATH-COSTS FOR COMPARISON")

        # Look up which rack each suggested location belongs to
        hot_loc_guid = hot_data["suggested_location_guid"]
        cold_loc_guid = cold_data["suggested_location_guid"]

        # Find the location codes and their parent nodes
        hot_loc = next(
            (loc for loc in all_locations if loc["guid"] == hot_loc_guid), None
        )
        cold_loc = next(
            (loc for loc in all_locations if loc["guid"] == cold_loc_guid), None
        )

        # Get the parent node for each to compute actual distance
        hot_node_resp = await client.get(
            f"/api/nwms/wh-layout-node-locations",
            params={"layout_node_guid": hot_loc["layout_node_guid"] if hot_loc else ""},
            headers=headers,
            timeout=120.0,
        ) if hot_loc else None

        # We already know the node positions from setup, so compute directly
        # We need to look up which node each location belongs to
        hot_pick_cost = None
        cold_pick_cost = None

        for loc in all_locations:
            if loc["guid"] == hot_loc_guid:
                # Find its parent node position
                node_resp = await client.get(
                    f"/api/nwms/wh-layout-nodes/{loc['layout_node_guid']}",
                    headers=headers,
                    timeout=120.0,
                )
                if node_resp.status_code == 200:
                    node = node_resp.json()
                    hot_pick_cost = math.sqrt(
                        (node["x"] - shipping_x) ** 2 + (node["y"] - shipping_y) ** 2
                    )
                    print(f"  HOT location {loc.get('location_code', loc['guid'])} "
                          f"on node at ({node['x']},{node['y']})")
                    print(f"    pick-path-cost = {hot_pick_cost:.2f}")

            if loc["guid"] == cold_loc_guid:
                node_resp = await client.get(
                    f"/api/nwms/wh-layout-nodes/{loc['layout_node_guid']}",
                    headers=headers,
                    timeout=120.0,
                )
                if node_resp.status_code == 200:
                    node = node_resp.json()
                    cold_pick_cost = math.sqrt(
                        (node["x"] - shipping_x) ** 2 + (node["y"] - shipping_y) ** 2
                    )
                    print(f"  COLD location {loc.get('location_code', loc['guid'])} "
                          f"on node at ({node['x']},{node['y']})")
                    print(f"    pick-path-cost = {cold_pick_cost:.2f}")

        # -- Verify the definition of done ------------------------------------
        rule("DEFINITION OF DONE")

        if hot_pick_cost is None or cold_pick_cost is None:
            print("  FAIL — could not resolve pick-path-costs for both suggestions")
            return 1

        print(f"\n  HOT-WIDGET (trending-up)     pick-path-cost: {hot_pick_cost:.2f}")
        print(f"  COLD-WIDGET (declining-demand) pick-path-cost: {cold_pick_cost:.2f}")
        print()

        passed = hot_pick_cost < cold_pick_cost
        print(
            f"  trending-up product's location is {'CLOSER' if passed else 'NOT closer'} "
            f"to shipping than declining-demand product's."
        )
        print()

        # Also verify the DataHub documents were written
        hot_datahub = hot_data.get("datahub", {})
        cold_datahub = cold_data.get("datahub", {})
        hot_doc_ok = hot_datahub.get("status") == "ok" if hot_datahub else False
        cold_doc_ok = cold_datahub.get("status") == "ok" if cold_datahub else False

        print(f"  HOT DataHub document:  {'published' if hot_doc_ok else 'FAILED'} "
              f"({hot_datahub.get('document_urn', 'none')})")
        print(f"  COLD DataHub document: {'published' if cold_doc_ok else 'FAILED'} "
              f"({cold_datahub.get('document_urn', 'none')})")

        # Actually verify this rather than asserting it: a suggestion must pre-fill
        # the fields without moving the task out of 'pending' — that's the whole
        # point of the human confirmation checkpoint in agent_specifications.md §4.
        hot_task_check = await client.get(
            f"/api/nwms/putaway-tasks/{hot_task_guid}", headers=headers, timeout=60.0
        )
        cold_task_check = await client.get(
            f"/api/nwms/putaway-tasks/{cold_task_guid}", headers=headers, timeout=60.0
        )
        still_pending = (
            hot_task_check.status_code == 200
            and cold_task_check.status_code == 200
            and hot_task_check.json().get("status") == "pending"
            and cold_task_check.json().get("status") == "pending"
        )

        rule()
        print(f"  Definition of done (hot closer than cold): {'PASS' if passed else 'FAIL'}")
        print(f"  DataHub rationale documents published:     {'PASS' if (hot_doc_ok and cold_doc_ok) else 'FAIL'}")
        print(f"  Status stayed 'pending' (not auto-allocated): {'PASS' if still_pending else 'FAIL'}")
        return 0 if (passed and hot_doc_ok and cold_doc_ok and still_pending) else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "urllib3", "google_genai", "datahub"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    sys.exit(asyncio.run(main()))
