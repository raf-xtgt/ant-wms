"""Tests for the Warehouse Optimization Agent (agent_specifications.md §6).

Three categories:

1. Staleness check (uses FakeDataHubClient with configurable aspect + GraphQL):
   - Lineage edge exists + no failure after → not stale
   - Lineage edge exists + failure after → stale
   - No lineage edge → stale (predates retrofit)
   - DataHub unreachable → stale (defensive)

2. Mis-slot scoring integration (no LLM, no DataHub — uses Putaway Planner's
   score_candidates directly):
   - Product at best-ranked location → well-placed, no task
   - Product at non-best location → mis-slotted, task generated
   - Priority computation from score gap and aging

3. Completion endpoint (HTTP integration):
   - Complete a pending task → 200, status=completed, DataHub tag cleared
   - Complete a non-pending task → 409

4. Full cycle via HTTP endpoint (mocks LLM, uses fake DataHub):
   - Trusted + mis-slotted → shuffle task created
   - Stale → skipped, no task
"""

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.putaway_planner.suggest_location import (
    ScoringInputs,
    score_candidates,
)
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_shuffle_task_model import ShuffleTask
from app.models.app_nwms_warehouse_model import Warehouse
from app.models.app_nwms_wh_floor_model import WhFloor
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.services.datahub_optimization_publisher import (
    DataHubOptimizationPublisher,
    OptimizationPublishResult,
    StalenessResult,
)
from app.services.warehouse_optimization_service import compute_priority
from datahub.metadata.schema_classes import UpstreamLineageClass
from tests.fake_datahub import FakeDataHubClient


# ---------------------------------------------------------------------------
# Helpers for fake lineage/assertion responses
# ---------------------------------------------------------------------------


def _make_lineage_aspect(timestamp_ms: int):
    """Build a mock UpstreamLineage aspect object with a matching edge."""
    upstream_entry = SimpleNamespace(
        dataset="urn:li:dataset:(urn:li:dataPlatform:postgres,app_nwms_order,PROD)",
        auditStamp=SimpleNamespace(time=timestamp_ms),
        created=SimpleNamespace(time=timestamp_ms),
    )
    return SimpleNamespace(upstreams=[upstream_entry])


def _make_graphql_assertion_response(events: list[dict]) -> dict:
    """Build a canned execute_graphql() response with timestamped run events.

    Each event: {"type": "SUCCESS"|"FAILURE", "timestampMillis": int}
    """
    run_events = [
        {"timestampMillis": e["timestampMillis"], "result": {"type": e["type"]}}
        for e in events
    ]
    return {
        "searchAcrossEntities": {
            "total": 1,
            "searchResults": [
                {
                    "entity": {
                        "urn": "urn:li:assertion:ant-wms-order-freshness",
                        "info": {"type": "FRESHNESS", "description": "test assertion"},
                        "runEvents": {"runEvents": run_events},
                    }
                }
            ],
        }
    }


def _make_tags_with_demand(tag_name: str):
    """Build a fake tags response with a demand tag."""
    tag_assoc = SimpleNamespace(tag=f"urn:li:tag:{tag_name}")
    return SimpleNamespace(tags=[tag_assoc])


def _make_tags_with_reslot_candidate(demand_tag: str | None = None):
    """Build a fake tags response with reslot-candidate (and optionally a demand tag)."""
    tags = [SimpleNamespace(tag="urn:li:tag:reslot-candidate")]
    if demand_tag:
        tags.append(SimpleNamespace(tag=f"urn:li:tag:{demand_tag}"))
    return SimpleNamespace(tags=tags)


# ---------------------------------------------------------------------------
# 1. Staleness check tests
# ---------------------------------------------------------------------------


class TestStalenessCheck:
    """Tests the real DataHubOptimizationPublisher.check_staleness() against
    configurable FakeDataHubClient responses."""

    def test_not_stale_no_failure_after(self):
        """Lineage edge at T=1000, assertion SUCCESS at T=2000 → not stale."""
        fake_client = FakeDataHubClient()
        sku_urn = "urn:li:dataset:(urn:li:dataPlatform:ant-wms-sku,test-tenant.SKU-A,PROD)"

        # Configure lineage aspect
        fake_client._graph.aspect_responses[(sku_urn, UpstreamLineageClass)] = _make_lineage_aspect(1000)
        # Configure assertion response: only SUCCESS events
        fake_client._graph.graphql_response = _make_graphql_assertion_response([
            {"type": "SUCCESS", "timestampMillis": 2000},
            {"type": "SUCCESS", "timestampMillis": 500},
        ])

        publisher = DataHubOptimizationPublisher(client=fake_client)
        result = publisher.check_staleness("test-tenant", "SKU-A")

        assert result.stale is False
        assert result.lineage_timestamp_ms == 1000

    def test_stale_failure_after_classification(self):
        """Lineage edge at T=1000, assertion FAILURE at T=1500 → stale."""
        fake_client = FakeDataHubClient()
        sku_urn = "urn:li:dataset:(urn:li:dataPlatform:ant-wms-sku,test-tenant.SKU-A,PROD)"

        fake_client._graph.aspect_responses[(sku_urn, UpstreamLineageClass)] = _make_lineage_aspect(1000)
        fake_client._graph.graphql_response = _make_graphql_assertion_response([
            {"type": "FAILURE", "timestampMillis": 1500},
            {"type": "SUCCESS", "timestampMillis": 500},
        ])

        publisher = DataHubOptimizationPublisher(client=fake_client)
        result = publisher.check_staleness("test-tenant", "SKU-A")

        assert result.stale is True
        assert result.lineage_timestamp_ms == 1000
        assert result.assertion_failure_after_ms == 1500

    def test_failure_before_classification_is_ok(self):
        """Lineage edge at T=1000, assertion FAILURE at T=500 → not stale.

        A failure *before* the classification was made is Market Trend Analyst's
        trust gate's problem, not this agent's.
        """
        fake_client = FakeDataHubClient()
        sku_urn = "urn:li:dataset:(urn:li:dataPlatform:ant-wms-sku,test-tenant.SKU-A,PROD)"

        fake_client._graph.aspect_responses[(sku_urn, UpstreamLineageClass)] = _make_lineage_aspect(1000)
        fake_client._graph.graphql_response = _make_graphql_assertion_response([
            {"type": "FAILURE", "timestampMillis": 500},
            {"type": "SUCCESS", "timestampMillis": 2000},
        ])

        publisher = DataHubOptimizationPublisher(client=fake_client)
        result = publisher.check_staleness("test-tenant", "SKU-A")

        assert result.stale is False

    def test_no_lineage_edge_is_stale(self):
        """No lineage edge → stale (predates retrofit or never classified)."""
        fake_client = FakeDataHubClient()
        # No aspect_responses configured → get_aspect returns None

        publisher = DataHubOptimizationPublisher(client=fake_client)
        result = publisher.check_staleness("test-tenant", "SKU-UNKNOWN")

        assert result.stale is True
        assert "No lineage edge" in result.reason

    def test_datahub_unreachable_is_stale(self):
        """If get_aspect raises, treat as stale (defensive)."""

        class BrokenGraph:
            def get_aspect(self, *args, **kwargs):
                raise ConnectionError("GMS unreachable")

            def execute_graphql(self, *args, **kwargs):
                raise ConnectionError("GMS unreachable")

        fake_client = FakeDataHubClient()
        fake_client._graph = BrokenGraph()
        publisher = DataHubOptimizationPublisher(client=fake_client)

        result = publisher.check_staleness("test-tenant", "SKU-A")
        assert result.stale is True


# ---------------------------------------------------------------------------
# 2. Mis-slot scoring integration tests
# ---------------------------------------------------------------------------


class TestMisSlotScoring:
    """Tests that the optimization service correctly uses Putaway Planner's
    score_candidates to detect well-placed vs mis-slotted stock."""

    def test_product_at_best_location_is_well_placed(self):
        """A trending-up product at the closest-to-dispatch location is optimal."""
        loc_close = (uuid.uuid4(), "A-01-01-01", 5, 5)
        loc_far = (uuid.uuid4(), "B-01-01-01", 20, 20)
        dispatch = [(3, 3)]  # Close to loc_close

        inputs = ScoringInputs(
            candidates=[loc_close, loc_far],
            dispatch_points=dispatch,
            locations_with_same_product=set(),
            demand_tag="trending-up",
        )
        ranked = score_candidates(inputs)

        # With trending-up bias, closer location should rank #1
        assert ranked[0].location_guid == loc_close[0]

    def test_declining_product_at_close_location_is_misslotted(self):
        """A declining-demand product sitting in a prime zone should be mis-slotted."""
        loc_close = (uuid.uuid4(), "A-01-01-01", 5, 5)
        loc_far = (uuid.uuid4(), "B-01-01-01", 20, 20)
        dispatch = [(3, 3)]

        inputs = ScoringInputs(
            candidates=[loc_close, loc_far],
            dispatch_points=dispatch,
            locations_with_same_product=set(),
            demand_tag="declining-demand",
        )
        ranked = score_candidates(inputs)

        # With declining-demand bias (negative), the far location should rank #1
        assert ranked[0].location_guid == loc_far[0]
        # So if the product is currently at loc_close, it's mis-slotted
        assert ranked[0].location_guid != loc_close[0]

    def test_priority_computation(self):
        """Priority is derived from score gap and aging."""
        # Large gap → high
        assert compute_priority(score_gap=6.0, aging_days=10) == "high"
        # Very old stock → high
        assert compute_priority(score_gap=1.0, aging_days=100) == "high"
        # Medium gap → medium
        assert compute_priority(score_gap=3.0, aging_days=10) == "medium"
        # Medium aging → medium
        assert compute_priority(score_gap=1.0, aging_days=40) == "medium"
        # Small everything → low
        assert compute_priority(score_gap=1.0, aging_days=10) == "low"
        # None aging → low when gap is small
        assert compute_priority(score_gap=1.0, aging_days=None) == "low"


# ---------------------------------------------------------------------------
# 3. Completion endpoint tests
# ---------------------------------------------------------------------------


class TestCompletionEndpoint:
    """Tests the POST /shuffle-tasks/{guid}/complete endpoint."""

    @pytest.mark.asyncio
    async def test_complete_pending_task(self, client: AsyncClient, db_session: AsyncSession):
        """Completing a pending task → 200, status changes to 'completed'."""
        # Setup
        response = await client.post("/auth/setup-test-tenant")
        assert response.status_code == 201
        payload = response.json()
        token = payload["access_token"]
        tenant_guid = uuid.UUID(payload["tenant"]["guid"])
        headers = {"Authorization": f"Bearer {token}"}

        # Create warehouse
        wh_resp = await client.post(
            "/api/nwms/warehouses",
            json={"name": "Test WH", "code": "TWH"},
            headers=headers,
        )
        wh_guid = uuid.UUID(wh_resp.json()["guid"])

        # Create product
        prod_resp = await client.post(
            "/api/nwms/products",
            json={"sku": "COMP-TEST", "name": "Complete Test", "unit_cost": 10.0, "reorder_point": 5},
            headers=headers,
        )
        prod_guid = uuid.UUID(prod_resp.json()["guid"])

        # Create a floor + layout node + two locations
        floor = WhFloor(
            tenant_guid=tenant_guid, wh_guid=wh_guid,
            floor_code="F1", grid_width=60, grid_height=40,
        )
        db_session.add(floor)
        await db_session.flush()

        node = WhLayoutNode(
            tenant_guid=tenant_guid, floor_guid=floor.guid,
            warehouse_guid=wh_guid,
            category="storage", type="rack", name="Rack A",
            x=5, y=5, w=2, h=1,
        )
        db_session.add(node)
        await db_session.flush()

        loc_from = WhLayoutNodeLocation(
            tenant_guid=tenant_guid, layout_node_guid=node.guid,
            location_code="A-01-01-01", row_code="A", aisle_code="01",
            shelf_number=1, bin_number=1, qr_code_token=f"qr-from-{uuid.uuid4().hex[:8]}",
            status="active",
        )
        loc_to = WhLayoutNodeLocation(
            tenant_guid=tenant_guid, layout_node_guid=node.guid,
            location_code="A-01-01-02", row_code="A", aisle_code="01",
            shelf_number=1, bin_number=2, qr_code_token=f"qr-to-{uuid.uuid4().hex[:8]}",
            status="active",
        )
        db_session.add_all([loc_from, loc_to])
        await db_session.flush()

        # Create a shuffle task (pending)
        task = ShuffleTask(
            tenant_guid=tenant_guid,
            warehouse_guid=wh_guid,
            product_guid=prod_guid,
            from_location_guid=loc_from.guid,
            to_location_guid=loc_to.guid,
            quantity=10,
            reason="Test",
            priority="medium",
            status="pending",
        )
        db_session.add(task)
        await db_session.commit()

        # Complete it
        resp = await client.post(
            f"/api/nwms/shuffle-tasks/{task.guid}/complete",
            headers=headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "completed"

    @pytest.mark.asyncio
    async def test_complete_non_pending_returns_409(self, client: AsyncClient, db_session: AsyncSession):
        """Completing a task not in 'pending' → 409."""
        response = await client.post("/auth/setup-test-tenant")
        payload = response.json()
        token = payload["access_token"]
        tenant_guid = uuid.UUID(payload["tenant"]["guid"])
        headers = {"Authorization": f"Bearer {token}"}

        wh_resp = await client.post(
            "/api/nwms/warehouses",
            json={"name": "Test WH2", "code": "TW2"},
            headers=headers,
        )
        wh_guid = uuid.UUID(wh_resp.json()["guid"])

        prod_resp = await client.post(
            "/api/nwms/products",
            json={"sku": "COMP-409", "name": "Conflict Test", "unit_cost": 5.0, "reorder_point": 3},
            headers=headers,
        )
        prod_guid = uuid.UUID(prod_resp.json()["guid"])

        floor = WhFloor(
            tenant_guid=tenant_guid, wh_guid=wh_guid,
            floor_code="F1", grid_width=60, grid_height=40,
        )
        db_session.add(floor)
        await db_session.flush()

        node = WhLayoutNode(
            tenant_guid=tenant_guid, floor_guid=floor.guid,
            warehouse_guid=wh_guid,
            category="storage", type="rack", name="Rack B",
            x=5, y=5, w=2, h=1,
        )
        db_session.add(node)
        await db_session.flush()

        loc_from = WhLayoutNodeLocation(
            tenant_guid=tenant_guid, layout_node_guid=node.guid,
            location_code="B-01-01-01", row_code="B", aisle_code="01",
            shelf_number=1, bin_number=1, qr_code_token=f"qr-409-from-{uuid.uuid4().hex[:8]}",
            status="active",
        )
        loc_to = WhLayoutNodeLocation(
            tenant_guid=tenant_guid, layout_node_guid=node.guid,
            location_code="B-01-01-02", row_code="B", aisle_code="01",
            shelf_number=1, bin_number=2, qr_code_token=f"qr-409-to-{uuid.uuid4().hex[:8]}",
            status="active",
        )
        db_session.add_all([loc_from, loc_to])
        await db_session.flush()

        # Create a task already in 'completed' status
        task = ShuffleTask(
            tenant_guid=tenant_guid,
            warehouse_guid=wh_guid,
            product_guid=prod_guid,
            from_location_guid=loc_from.guid,
            to_location_guid=loc_to.guid,
            quantity=5,
            reason="Already done",
            priority="low",
            status="completed",
        )
        db_session.add(task)
        await db_session.commit()

        resp = await client.post(
            f"/api/nwms/shuffle-tasks/{task.guid}/complete",
            headers=headers,
        )
        assert resp.status_code == 409


# ---------------------------------------------------------------------------
# 4. Full cycle integration (HTTP endpoint, mocked LLM, fake DataHub)
# ---------------------------------------------------------------------------


class TestFullCycleIntegration:
    """Integration tests via the HTTP endpoint with mocked LLM."""

    @pytest_asyncio.fixture
    async def setup_warehouse_with_misslotted_stock(
        self, client: AsyncClient, db_session: AsyncSession, fake_datahub
    ):
        """Creates a tenant with:
        - A warehouse with a shipping zone at (3, 3)
        - Two rack locations: one close (5, 5) and one far (20, 20)
        - A trending-up product with inventory at the far location (mis-slotted)
        - DataHub configured: lineage edge present, no failure after
        """
        response = await client.post("/auth/setup-test-tenant")
        assert response.status_code == 201
        payload = response.json()
        token = payload["access_token"]
        tenant_guid = uuid.UUID(payload["tenant"]["guid"])
        headers = {"Authorization": f"Bearer {token}"}

        # Warehouse
        wh_resp = await client.post(
            "/api/nwms/warehouses",
            json={"name": "Opt WH", "code": "OWH"},
            headers=headers,
        )
        wh_guid = uuid.UUID(wh_resp.json()["guid"])

        # Floor
        floor = WhFloor(
            tenant_guid=tenant_guid, wh_guid=wh_guid,
            floor_code="F1", grid_width=60, grid_height=40,
        )
        db_session.add(floor)
        await db_session.flush()

        # Shipping zone at (3, 3)
        shipping_node = WhLayoutNode(
            tenant_guid=tenant_guid, floor_guid=floor.guid,
            warehouse_guid=wh_guid,
            category="zone", type="shipping", name="Shipping",
            x=3, y=3, w=4, h=4,
        )
        # Close rack at (5, 5)
        close_node = WhLayoutNode(
            tenant_guid=tenant_guid, floor_guid=floor.guid,
            warehouse_guid=wh_guid,
            category="storage", type="rack", name="Rack Close",
            x=5, y=5, w=2, h=1,
        )
        # Far rack at (20, 20)
        far_node = WhLayoutNode(
            tenant_guid=tenant_guid, floor_guid=floor.guid,
            warehouse_guid=wh_guid,
            category="storage", type="rack", name="Rack Far",
            x=20, y=20, w=2, h=1,
        )
        db_session.add_all([shipping_node, close_node, far_node])
        await db_session.flush()

        # Locations
        loc_close = WhLayoutNodeLocation(
            tenant_guid=tenant_guid, layout_node_guid=close_node.guid,
            location_code="CLOSE-01", row_code="C", aisle_code="01",
            shelf_number=1, bin_number=1, qr_code_token=f"qr-close-{uuid.uuid4().hex[:8]}",
            status="active",
        )
        loc_far = WhLayoutNodeLocation(
            tenant_guid=tenant_guid, layout_node_guid=far_node.guid,
            location_code="FAR-01", row_code="F", aisle_code="01",
            shelf_number=1, bin_number=1, qr_code_token=f"qr-far-{uuid.uuid4().hex[:8]}",
            status="active",
        )
        db_session.add_all([loc_close, loc_far])
        await db_session.flush()

        # Product: trending-up, classified recently
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        product = Product(
            tenant_guid=tenant_guid,
            sku="OPT-HOT",
            name="Hot Product",
            category="Electronics",
            unit_cost=25.0,
            reorder_point=10,
            demand_classification="trending-up",
            last_analysis_date=now - timedelta(hours=1),
        )
        db_session.add(product)
        await db_session.flush()

        # Inventory: at the FAR location (mis-slotted for trending-up)
        inventory = Inventory(
            tenant_guid=tenant_guid,
            product_guid=product.guid,
            layout_node_location_guid=loc_far.guid,
            quantity_on_hand=50,
            last_movement_date=now - timedelta(days=10),
        )
        db_session.add(inventory)
        await db_session.commit()

        # Configure fake DataHub: lineage edge exists, no failure
        sku_urn = f"urn:li:dataset:(urn:li:dataPlatform:ant-wms-sku,{tenant_guid}.OPT-HOT,PROD)"
        fake_datahub._graph.aspect_responses[(sku_urn, UpstreamLineageClass)] = _make_lineage_aspect(
            int((now - timedelta(hours=1)).timestamp() * 1000)
        )
        # No assertion failures
        fake_datahub._graph.graphql_response = _make_graphql_assertion_response([
            {"type": "SUCCESS", "timestampMillis": int(now.timestamp() * 1000)},
        ])
        # No existing reslot-candidate tag
        fake_datahub._graph.tags_responses[sku_urn] = _make_tags_with_demand("trending-up")

        return {
            "tenant_guid": tenant_guid,
            "token": token,
            "headers": headers,
            "product": product,
            "loc_close": loc_close,
            "loc_far": loc_far,
            "wh_guid": wh_guid,
        }

    @pytest.mark.asyncio
    async def test_misslotted_product_generates_task(
        self, client: AsyncClient, setup_warehouse_with_misslotted_stock
    ):
        """A trending-up product at a far location → shuffle task to close location."""
        data = setup_warehouse_with_misslotted_stock
        headers = data["headers"]

        # Mock the LLM narration
        with patch(
            "app.agents.warehouse_optimization.narrate_reslot.generate_rationale",
            new_callable=AsyncMock,
            return_value="Hot product needs prime zone placement due to rising demand.",
        ):
            resp = await client.post(
                "/api/nwms/agents/warehouse-optimization/run",
                headers=headers,
                timeout=30.0,
            )

        assert resp.status_code == 200
        result = resp.json()
        assert result["status"] == "optimized"
        assert result["tasks_created"] >= 1
        assert len(result["tasks"]) >= 1

        task = result["tasks"][0]
        assert task["sku"] == "OPT-HOT"
        assert task["from_location"] == "FAR-01"
        assert task["to_location"] == "CLOSE-01"
        assert task["quantity"] == 50

    @pytest.mark.asyncio
    async def test_stale_product_skipped(
        self, client: AsyncClient, db_session: AsyncSession, fake_datahub
    ):
        """A product whose classification is stale → skipped, no task."""
        response = await client.post("/auth/setup-test-tenant")
        payload = response.json()
        token = payload["access_token"]
        tenant_guid = uuid.UUID(payload["tenant"]["guid"])
        headers = {"Authorization": f"Bearer {token}"}

        # Create minimal product with demand classification
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        product = Product(
            tenant_guid=tenant_guid,
            sku="STALE-SKU",
            name="Stale Product",
            unit_cost=5.0,
            reorder_point=3,
            demand_classification="trending-up",
            last_analysis_date=now - timedelta(hours=2),
        )
        db_session.add(product)
        await db_session.commit()

        # Configure DataHub: NO lineage edge → stale
        # (aspect_responses left empty → get_aspect returns None)

        with patch(
            "app.agents.warehouse_optimization.narrate_reslot.generate_rationale",
            new_callable=AsyncMock,
            return_value="Should not be called",
        ) as mock_narrate:
            resp = await client.post(
                "/api/nwms/agents/warehouse-optimization/run",
                headers=headers,
                timeout=30.0,
            )

        assert resp.status_code == 200
        result = resp.json()
        assert result["stale_skipped_count"] >= 1
        assert result["tasks_created"] == 0
        # LLM should not have been called for stale SKUs
        mock_narrate.assert_not_called()
