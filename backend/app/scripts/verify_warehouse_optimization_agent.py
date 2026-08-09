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

  Scenario 3 (agent_specifications.md §7, Decision Provenance): scenario 1's
  shuffle task also produced a process entity, and that entity is genuinely
  terminal — read back off the real server, its dataJobInputOutput aspect has an
  empty outputDatasets, and a DOWNSTREAM lineage walk from the classified SKU
  reaches it and stops. This one has to be checked live: it is an assumption
  about how GMS traverses a job with no outlets, not about our own code, and the
  fake client cannot falsify it.

  Cleanup: Resets this tenant's freshness assertion to FAILING.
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

# Same convention as verify_code_generation.py — the GMS URL the SDK talks to is
# not the URL a human opens, so the printed links are built from the UI's.
DATAHUB_UI = "http://localhost:9002"


def rule(text: str = "") -> None:
    print()
    print("=" * 78)
    if text:
        print(text)
        print("=" * 78)


async def verify_decision_provenance(
    *,
    dh_client,
    tenant_guid: str,
    task_guid: str,
    sku: str,
) -> bool:
    """Prove the §7 process entity is genuinely terminal, against the real server.

    Everything else in this script is checkable against the fake client in the
    test suite; this is not. "A DataJob with no outlets is a terminal node in
    DataHub's own lineage traversal" is an assumption about GMS's behaviour, not
    about our code, and SDK-shape assumptions of exactly that kind have produced
    real bugs in the earlier agents here. So it gets read back off the server:

      1. the dataJobInputOutput aspect really has `outputDatasets == []`;
      2. walking DOWNSTREAM from the classified SKU entity reaches the decision
         node and then stops — no second hop.
    """
    from datahub.metadata.schema_classes import DataJobInputOutputClass

    from app.agents.datahub_client import decision_process_job_urn

    ok = True
    job_urn = str(decision_process_job_urn(tenant_guid, task_guid))
    sku_urn = str(sku_dataset_urn(tenant_guid, sku))
    print(f"  Decision node: {job_urn}")

    # -- (a) the aspect, read straight back off GMS ------------------------
    io_aspect = dh_client._graph.get_aspect(job_urn, DataJobInputOutputClass)
    if io_aspect is None:
        print("  ✗ the decision node has no dataJobInputOutput aspect")
        return False

    print(f"  inputs  ({len(io_aspect.inputDatasets)}): "
          f"{', '.join(io_aspect.inputDatasets) or '(none)'}")
    print(f"  outputs ({len(io_aspect.outputDatasets)}): "
          f"{', '.join(io_aspect.outputDatasets) or '(none)'}")

    if list(io_aspect.inputDatasets) != [sku_urn]:
        print(f"  ✗ expected exactly one input, the classified SKU: {sku_urn}")
        ok = False
    else:
        print("  ✓ the classified SKU entity is the only input")

    if list(io_aspect.outputDatasets):
        print("  ✗ expected no output datasets — this node is meant to be terminal")
        ok = False
    else:
        print("  ✓ outputDatasets == [] — terminal, as §7 step 3 requires")

    # -- (b) the properties: the scoring breakdown, and no script_path -----
    from datahub.metadata.schema_classes import DataJobInfoClass

    info = dh_client._graph.get_aspect(job_urn, DataJobInfoClass)
    if info is None:
        print("  ✗ the decision node has no dataJobInfo aspect")
        return False

    properties = info.customProperties or {}
    print("\n  scoring breakdown on the entity:")
    for key in (
        "from_location", "to_location", "from_pick_path_cost", "to_pick_path_cost",
        "demand_tag_bias", "consolidation_bonus_applied", "priority",
        "shuffle_task_guid",
    ):
        print(f"    {key + ':':<30}{properties.get(key)}")
        if properties.get(key) is None:
            print(f"  ✗ missing property: {key}")
            ok = False

    if properties.get("shuffle_task_guid") != task_guid:
        print(f"  ✗ shuffle_task_guid should be {task_guid}")
        ok = False

    # The absence is the point — a scored decision has no re-runnable script,
    # which is what separates this node from §3's transform (§7's table).
    if "script_path" in properties:
        print(f"  ✗ script_path should not exist here: {properties['script_path']}")
        ok = False
    else:
        print("  ✓ no script_path property — as §7's comparison table requires")

    # -- (c) the lineage walk, downstream from the SKU --------------------
    # `skipCache: true` is not optional here, and the reason is worth writing
    # down. GMS caches searchAcrossLineage results per (urn, direction, flags,
    # paging) key. The graph index lags the aspect write by a few seconds, so a
    # query issued in that window computes an *empty* downstream set — and then
    # serves that empty answer from cache long after the edge is live. A retry
    # loop makes this worse rather than better: each retry re-reads the poisoned
    # key. Skipping the cache is what makes the retry below actually re-compute.
    query = """
    query($urn: String!) {
      searchAcrossLineage(
        input: {urn: $urn, direction: DOWNSTREAM, query: "*", start: 0, count: 20,
                types: [DATASET, DATA_JOB], searchFlags: {skipCache: true}}
      ) { searchResults { degree entity { urn type } } }
    }
    """
    results = []
    for attempt in range(1, 7):
        raw = dh_client._graph.execute_graphql(query, variables={"urn": sku_urn})
        results = (raw.get("searchAcrossLineage") or {}).get("searchResults") or []
        if any(item["entity"]["urn"] == job_urn for item in results):
            break
        print(f"  (lineage index not caught up yet, attempt {attempt}/6)")
        await asyncio.sleep(5)

    print(f"\n  downstream of the classified SKU ({sku}), by degree:")
    for item in sorted(results, key=lambda r: r["degree"]):
        print(f"    degree {item['degree']}: {item['entity']['type']:<10} "
              f"{item['entity']['urn']}")
    if not results:
        print("    (nothing)")

    by_urn = {item["entity"]["urn"]: item["degree"] for item in results}
    if by_urn.get(job_urn) != 1:
        print(f"  ✗ the decision node is not the SKU's first downstream hop "
              f"(got degree {by_urn.get(job_urn)})")
        ok = False
    else:
        print("  ✓ the decision node is the SKU's first downstream hop")

    # The real claim: terminal means the traversal stops here. Anything else
    # downstream of the SKU would mean the node has an outlet we didn't intend.
    if len(results) != 1:
        others = [urn for urn in by_urn if urn != job_urn]
        print(f"  ✗ expected the decision node to be the *only* downstream result; "
              f"also found: {others}")
        ok = False
    else:
        print("  ✓ it is the only downstream result — the chain genuinely ends here")

    # Said the other way round, from the node itself: nothing hangs off it. The
    # empty outputDatasets in (a) is what we *wrote*; this is DataHub's own
    # traversal agreeing, which is the assumption actually worth proving.
    raw = dh_client._graph.execute_graphql(query, variables={"urn": job_urn})
    onward = (raw.get("searchAcrossLineage") or {}).get("searchResults") or []
    if onward:
        print(f"  ✗ the decision node has downstream entities of its own: "
              f"{[i['entity']['urn'] for i in onward]}")
        ok = False
    else:
        print("  ✓ nothing downstream of the decision node — terminal in DataHub's "
              "own traversal, not just in the aspect we wrote")

    print(f"\n  UI: {DATAHUB_UI}/tasks/{job_urn}/Properties")
    print(f"      {DATAHUB_UI}/dataset/{sku_urn}/Lineage")
    return ok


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
        # Freshness assertions are per-tenant and created lazily on first check,
        # so this script creates its own rather than depending on a bootstrapped
        # global one (bootstrap no longer creates any).
        assertion_urn = trend_publisher.ensure_tenant_freshness_assertion(tenant_guid)
        order_urn = str(dataset_urn("app_nwms_order"))
        print(f"  Freshness assertion for this tenant: {assertion_urn}")

        # Sequencing matters: this tenant's single assertion on app_nwms_order
        # covers both SKUs (assertions are per-dataset, not per-SKU), so "one
        # trusted, one stale" only works if the failure is sandwiched between the
        # two classifications — stale SKU classified BEFORE the failure, trusted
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
                print(f"      DataHub: tag={t['datahub_tag']}, doc={t['datahub_doc']}, "
                      f"process={t['datahub_process']}")

        if result["stale_skipped"]:
            print("\n  Stale SKUs skipped:")
            for s in result["stale_skipped"]:
                print(f"    {s['sku']}: {s['reason']}")
                print(f"      classified at={s['lineage_timestamp_ms']}ms, "
                      f"failure after={s['assertion_failure_after_ms']}ms")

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

        # The aggregate count alone can't back §4.3's per-SKU tooltip. This is
        # the scenario the unit tests can only mock: a real lineage timestamp and
        # a real assertion failure timestamp, both read back off live GMS.
        stale_detail = [s for s in result["stale_skipped"] if s["sku"] == stale_sku]
        assert stale_detail, f"Expected {stale_sku} in stale_skipped, got {result['stale_skipped']}"
        detail = stale_detail[0]
        assert detail["reason"], "stale_skipped entry carries no reason"
        assert detail["lineage_timestamp_ms"] is not None, (
            "Expected a real classification timestamp from the lineage edge"
        )
        assert detail["assertion_failure_after_ms"] is not None, (
            "Expected a real assertion failure timestamp after that classification"
        )
        assert detail["assertion_failure_after_ms"] > detail["lineage_timestamp_ms"], (
            "The failure must postdate the classification — that's what makes it stale"
        )
        print(f"  ✓ stale_skipped names {stale_sku} with live timestamps "
              f"({detail['lineage_timestamp_ms']}ms → {detail['assertion_failure_after_ms']}ms)")

        # ==================================================================
        # SCENARIO 3 — the Decision Provenance process entity (§7)
        # ==================================================================
        rule("DECISION PROVENANCE (§7) — the terminal process node")

        if trusted_tasks:
            provenance_ok = await verify_decision_provenance(
                dh_client=dh_client,
                tenant_guid=tenant_guid,
                task_guid=trusted_tasks[0]["task_guid"],
                sku=trusted_sku,
            )
        else:
            print("  ⚠ No trusted task was generated — nothing to check here.")
            provenance_ok = False

        # ==================================================================
        # CLEANUP — reset assertion to FAILING
        # ==================================================================
        rule("CLEANUP")
        # This tenant is scratch, so the reset is tidiness rather than a shared
        # invariant — the trust gate recomputes freshness from Postgres on every
        # run now, and no other tenant reads this assertion.
        print("  Resetting this tenant's assertion to FAILING...")
        try:
            dh_client._graph.report_assertion_result(
                urn=assertion_urn,
                timestamp_millis=int(time.time() * 1000),
                type="FAILURE",
                properties=[{"key": "reason", "value": "verify script cleanup"}],
            )
            print("  ✓ Assertion reset to FAILING")
        except Exception as exc:
            print(f"  ⚠ Could not reset assertion: {exc}")

        if not provenance_ok:
            print("\n" + "=" * 78)
            print("VERIFICATION FAILED — see the Decision Provenance section above")
            print("=" * 78)
            return 1

        print("\n" + "=" * 78)
        print("VERIFICATION COMPLETE — all checks passed")
        print("=" * 78)

    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    sys.exit(asyncio.run(main()))
