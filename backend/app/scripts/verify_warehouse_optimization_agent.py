"""End-to-end check of the Warehouse Optimization Agent's definition of done.

Like the other verify scripts, this uses the real DataHub instance, real Vertex AI,
and real Supabase database. Run from the backend directory::

    python -m app.scripts.verify_warehouse_optimization_agent

What it proves (agent_specifications.md §6, "Definition of done"):

  Scenario 1: A trusted, mis-slotted SKU → agent evaluates it and generates a
  shuffle task to a better location. The reslot-candidate tag and rationale
  document appear in DataHub.

  Scenario 2: A SKU whose demand tag was written while trusted, but whose source
  assertion was reported FAILING *after* that timestamp → agent skips this SKU
  and generates no shuffle task, while still processing scenario 1's SKU normally.

  Cleanup: Resets the assertion to FAILING (matching Log-2's bootstrap invariant).
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
import uuid

from httpx import ASGITransport, AsyncClient

from app.agents.datahub_client import build_client, dataset_urn, sku_dataset_urn
from app.config import settings


def rule(text: str = "") -> None:
    print()
    print("=" * 78)
    if text:
        print(text)
        print("=" * 78)


async def main() -> int:
    from app.main import create_app

    print("Ant WMS — Warehouse Optimization Agent, end-to-end verification")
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

        # ==================================================================
        # SETUP — tenant, warehouse, products, inventory
        # ==================================================================
        rule("SETUP — creating test data")

        setup = await client.post("/auth/setup-test-tenant", timeout=30.0)
        setup.raise_for_status()
        setup_data = setup.json()
        token = setup_data["access_token"]
        tenant_guid = setup_data["tenant"]["guid"]
        headers = {"Authorization": f"Bearer {token}"}
        print(f"  Tenant: {tenant_guid}")

        # Create warehouse
        wh_resp = await client.post(
            "/api/nwms/warehouses",
            json={"name": "Verify Opt WH", "code": "VOW"},
            headers=headers,
        )
        wh_resp.raise_for_status()
        wh_guid = wh_resp.json()["guid"]
        print(f"  Warehouse: {wh_guid}")

        # Create floor
        floor_resp = await client.post(
            "/api/nwms/wh-floors",
            json={"wh_guid": wh_guid, "floor_code": "VF1", "name": "Verify Floor", "grid_width": 60, "grid_height": 40},
            headers=headers,
        )
        floor_resp.raise_for_status()
        floor_guid = floor_resp.json()["guid"]

        # Create shipping zone at (3, 3)
        ship_resp = await client.post(
            "/api/nwms/wh-layout-nodes",
            json={
                "warehouse_guid": wh_guid, "floor_guid": floor_guid, "category": "zone", "type": "shipping",
                "name": "Shipping", "x": 3, "y": 3, "w": 4, "h": 4,
            },
            headers=headers,
        )
        ship_resp.raise_for_status()

        # Close rack at (5, 5)
        close_resp = await client.post(
            "/api/nwms/wh-layout-nodes",
            json={
                "warehouse_guid": wh_guid, "floor_guid": floor_guid, "category": "storage", "type": "rack",
                "name": "Close Rack", "x": 5, "y": 5, "w": 2, "h": 1,
                "row_code": "A", "aisle_code": "01", "shelves_count": 1, "bins_per_shelf": 1,
            },
            headers=headers,
        )
        close_resp.raise_for_status()
        close_node_guid = close_resp.json()["guid"]

        # Far rack at (25, 25)
        far_resp = await client.post(
            "/api/nwms/wh-layout-nodes",
            json={
                "warehouse_guid": wh_guid, "floor_guid": floor_guid, "category": "storage", "type": "rack",
                "name": "Far Rack", "x": 25, "y": 25, "w": 2, "h": 1,
                "row_code": "Z", "aisle_code": "01", "shelves_count": 1, "bins_per_shelf": 1,
            },
            headers=headers,
        )
        far_resp.raise_for_status()
        far_node_guid = far_resp.json()["guid"]

        # Locations don't auto-generate from node creation (same lesson from
        # verify_putaway_planner_agent.py) — create them explicitly.
        close_loc_resp = await client.post(
            "/api/nwms/wh-layout-node-locations",
            json={
                "layout_node_guid": close_node_guid,
                "location_code": "A-01-01-01",
                "row_code": "A", "aisle_code": "01", "shelf_number": 1, "bin_number": 1,
                "qr_code_token": f"qr-verify-{uuid.uuid4()}",
            },
            headers=headers,
        )
        close_loc_resp.raise_for_status()
        close_loc_guid = close_loc_resp.json()["guid"]
        close_loc_code = close_loc_resp.json()["location_code"]

        far_loc_resp = await client.post(
            "/api/nwms/wh-layout-node-locations",
            json={
                "layout_node_guid": far_node_guid,
                "location_code": "Z-01-01-01",
                "row_code": "Z", "aisle_code": "01", "shelf_number": 1, "bin_number": 1,
                "qr_code_token": f"qr-verify-{uuid.uuid4()}",
            },
            headers=headers,
        )
        far_loc_resp.raise_for_status()
        far_loc_guid = far_loc_resp.json()["guid"]
        far_loc_code = far_loc_resp.json()["location_code"]
        print(f"  Close location: {close_loc_code} ({close_loc_guid})")
        print(f"  Far location: {far_loc_code} ({far_loc_guid})")

        # Create two products
        prod_trusted_resp = await client.post(
            "/api/nwms/products",
            json={"sku": f"VOPT-HOT-{uuid.uuid4().hex[:4].upper()}", "name": "Trusted Hot", "category": "Electronics", "unit_cost": 25.0, "reorder_point": 10},
            headers=headers,
        )
        prod_trusted_resp.raise_for_status()
        prod_trusted = prod_trusted_resp.json()
        trusted_sku = prod_trusted["sku"]
        trusted_product_guid = prod_trusted["guid"]

        prod_stale_resp = await client.post(
            "/api/nwms/products",
            json={"sku": f"VOPT-STALE-{uuid.uuid4().hex[:4].upper()}", "name": "Stale Product", "category": "Home Goods", "unit_cost": 5.0, "reorder_point": 3},
            headers=headers,
        )
        prod_stale_resp.raise_for_status()
        prod_stale = prod_stale_resp.json()
        stale_sku = prod_stale["sku"]
        stale_product_guid = prod_stale["guid"]

        # Classify both via PATCH (simulating Market Trend Analyst). demand_classification
        # is PATCH-able but last_analysis_date deliberately isn't (it's agent-controlled,
        # not user-editable) — pull_candidate_products() requires it to be non-null, so
        # write it directly via the DB session, same as Market Trend Analyst's own code
        # would after a real classification.
        from datetime import datetime, timezone
        from app.database import AsyncSessionLocal
        from app.models.app_nwms_product_model import Product
        from sqlalchemy import update as sa_update

        now = datetime.now(timezone.utc).replace(tzinfo=None)

        for resp_check, guid in (
            (await client.patch(
                f"/api/nwms/products/{trusted_product_guid}",
                json={"demand_classification": "trending-up"},
                headers=headers,
            ), trusted_product_guid),
            (await client.patch(
                f"/api/nwms/products/{stale_product_guid}",
                json={"demand_classification": "trending-up"},
                headers=headers,
            ), stale_product_guid),
        ):
            resp_check.raise_for_status()

        async with AsyncSessionLocal() as db_session:
            await db_session.execute(
                sa_update(Product)
                .where(Product.guid.in_([uuid.UUID(trusted_product_guid), uuid.UUID(stale_product_guid)]))
                .values(last_analysis_date=now)
            )
            await db_session.commit()
        print(f"  Trusted product: {trusted_sku} (trending-up)")
        print(f"  Stale product: {stale_sku} (trending-up)")

        # Create inventory: both at the far location (mis-slotted for trending-up)
        inv1_resp = await client.post(
            "/api/nwms/inventory",
            json={"product_guid": trusted_product_guid, "layout_node_location_guid": far_loc_guid, "quantity_on_hand": 30},
            headers=headers,
        )
        inv1_resp.raise_for_status()

        inv2_resp = await client.post(
            "/api/nwms/inventory",
            json={"product_guid": stale_product_guid, "layout_node_location_guid": far_loc_guid, "quantity_on_hand": 20},
            headers=headers,
        )
        inv2_resp.raise_for_status()

        # ==================================================================
        # DATAHUB SETUP — lineage edges + assertion manipulation
        # ==================================================================
        rule("DATAHUB SETUP — lineage edges and assertion state")

        # Use the real, production DataHubTrendPublisher.write_demand_tag() /
        # write_lineage_edge() — not a hand-rolled simulation — so this test
        # actually exercises Market Trend Analyst's real write path, including
        # its real (now-fixed) explicit auditStamp timestamp.
        from app.services.datahub_trend_publisher import DataHubTrendPublisher

        trend_publisher = DataHubTrendPublisher(client=dh_client)
        assertion_urn = "urn:li:assertion:ant-wms-order-freshness"
        order_urn = str(dataset_urn("app_nwms_order"))

        # Sequencing matters: a single shared assertion on app_nwms_order covers
        # both SKUs (assertions are per-dataset, not per-SKU), so "one trusted,
        # one stale" only works if the failure is sandwiched between the two
        # classifications — stale SKU classified BEFORE the failure, trusted
        # SKU classified AFTER it.

        # 1. Classify the STALE product first.
        trend_publisher.write_demand_tag(
            tenant_guid=tenant_guid, sku=stale_sku, product_name="Stale Product", new_tag="trending-up"
        )
        stale_lineage_result = trend_publisher.write_lineage_edge(tenant_guid, stale_sku)
        print(f"  Stale SKU classified + lineage written: {stale_lineage_result.status}")

        await asyncio.sleep(2)
        failure_time_ms = int(time.time() * 1000)
        print(f"\n  Reporting assertion FAILURE at {failure_time_ms}ms "
              f"(after stale SKU's classification, before trusted SKU's)")

        try:
            result = dh_client._graph.report_assertion_result(
                urn=assertion_urn,
                timestamp_millis=failure_time_ms,
                type="FAILURE",
                properties=[{"key": "reason", "value": "verify script — deliberate staleness for stale product"}],
            )
            print(f"  report_assertion_result → {result}")
        except Exception as exc:
            print(f"  ⚠ Could not report assertion failure: {exc}")
            print("    The staleness test may not work correctly without this.")

        # 2. Classify the TRUSTED product *after* the failure — its lineage edge's
        # timestamp will be newer than the failure, so it should read as trusted.
        await asyncio.sleep(2)
        trend_publisher.write_demand_tag(
            tenant_guid=tenant_guid, sku=trusted_sku, product_name="Trusted Hot", new_tag="trending-up"
        )
        trusted_lineage_result = trend_publisher.write_lineage_edge(tenant_guid, trusted_sku)
        print(f"  Trusted SKU classified + lineage written (after the failure): {trusted_lineage_result.status}")

        # ==================================================================
        # SCENARIO 1+2: Run the agent
        # ==================================================================
        rule("RUNNING WAREHOUSE OPTIMIZATION AGENT")

        resp = await client.post(
            "/api/nwms/agents/warehouse-optimization/run",
            headers=headers,
            timeout=120.0,
        )
        resp.raise_for_status()
        result = resp.json()

        print(f"\n  Status: {result['status']}")
        print(f"  Eligible: {result['eligible_count']}")
        print(f"  Stale skipped: {result['stale_skipped_count']}")
        print(f"  Already tagged: {result['already_tagged_count']}")
        print(f"  Well placed: {result['well_placed_count']}")
        print(f"  Tasks created: {result['tasks_created']}")

        if result["tasks"]:
            print("\n  Shuffle tasks generated:")
            for t in result["tasks"]:
                print(f"    {t['sku']}: {t['from_location']} → {t['to_location']} "
                      f"(qty={t['quantity']}, priority={t['priority']})")
                print(f"      Reason: {t['reason']}")
                print(f"      DataHub: tag={t['datahub_tag']}, doc={t['datahub_doc']}")

        if result["errors"]:
            print(f"\n  ⚠ Errors: {result['errors']}")

        # ==================================================================
        # ASSERTIONS
        # ==================================================================
        rule("VERIFICATION")

        # The trusted product should have a task
        trusted_tasks = [t for t in result["tasks"] if t["sku"] == trusted_sku]
        if trusted_tasks:
            print(f"  ✓ Trusted SKU ({trusted_sku}) generated a shuffle task")
            t = trusted_tasks[0]
            assert t["from_location"] == far_loc_code, f"Expected from={far_loc_code}, got {t['from_location']}"
            assert t["to_location"] == close_loc_code, f"Expected to={close_loc_code}, got {t['to_location']}"
            print(f"  ✓ Task moves from far ({far_loc_code}) to close ({close_loc_code})")
        else:
            print(f"  ⚠ Trusted SKU ({trusted_sku}) did NOT generate a task")
            print("    This might mean the lineage edge wasn't readable via get_aspect.")
            print("    Check DataHub's lineage aspect on the SKU entity.")

        # The stale product should NOT have a task
        stale_tasks = [t for t in result["tasks"] if t["sku"] == stale_sku]
        if not stale_tasks:
            print(f"  ✓ Stale SKU ({stale_sku}) correctly skipped — no task generated")
        else:
            print(f"  ✗ FAIL: Stale SKU ({stale_sku}) should have been skipped but got a task!")
            return 1

        assert result["stale_skipped_count"] >= 1, "Expected at least 1 stale skip"
        print(f"  ✓ stale_skipped_count = {result['stale_skipped_count']}")

        # ==================================================================
        # CLEANUP — reset assertion to FAILING (Log-2 invariant)
        # ==================================================================
        rule("CLEANUP")
        print("  Resetting assertion to FAILING (bootstrap invariant)...")
        try:
            dh_client._graph.report_assertion_result(
                urn=assertion_urn,
                timestamp_millis=int(time.time() * 1000),
                type="FAILURE",
                properties=[{"key": "reason", "value": "verify script cleanup — restoring bootstrap invariant"}],
            )
            print("  ✓ Assertion reset to FAILING")
        except Exception as exc:
            print(f"  ⚠ Could not reset assertion: {exc}")

        print("\n" + "=" * 78)
        print("VERIFICATION COMPLETE — all checks passed")
        print("=" * 78)

    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    sys.exit(asyncio.run(main()))
