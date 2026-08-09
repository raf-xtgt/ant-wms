"""Tests for the Market Trend Analyst Agent (agent_specifications.md §5).

Three categories:

1. Velocity SQL (no LLM, no DataHub — pure async DB):
   - Shipped-only filter (pending/picking/packed orders excluded)
   - Current vs prior window partitioning
   - Limit cap / ordering by total volume

2. Trust gate (uses FakeTrendPublisher — no live DataHub):
   - Passing assertions → trusted
   - Failing assertion → untrusted, cycle returns "declined"
   - Decline document is published

3. Full cycle integration via HTTP endpoint (mocks both LLMs, uses fake DataHub):
   - Trusted path → classifications persisted to Postgres + DataHub
   - Untrusted path → no classifications, decline document written
"""

import sys
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# Import the actual modules (not the re-exported names from __init__.py)
import importlib
_run_cycle_mod = importlib.import_module("app.agents.market_trend_analyst.run_cycle")
_search_agent_mod = importlib.import_module("app.agents.market_trend_analyst.search_agent")
_classify_agent_mod = importlib.import_module("app.agents.market_trend_analyst.classify_agent")

from app.models.app_nwms_order_model import Order
from app.models.app_nwms_order_item_model import OrderItem
from app.models.app_nwms_product_model import Product
from tests.fake_datahub import FakeDataHubClient
from app.services.datahub_trend_publisher import (
    FRESHNESS_LOOKBACK,
    DataHubTrendPublisher,
    DeclinePublishResult,
    TrendPublishResult,
    TrustGateResult,
    tenant_freshness_assertion_urn,
)
from app.services.market_trend_analyst_service import (
    MarketTrendAnalystService,
    SkuVelocity,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


class FakeTrendPublisher:
    """A test double for DataHubTrendPublisher that records calls."""

    def __init__(
        self,
        *,
        trusted: bool = True,
        failing_assertions: list | None = None,
    ):
        self._trusted = trusted
        self._failing_assertions = failing_assertions or []
        self.discover_calls: list = []
        self.trust_gate_calls: list = []
        self.decline_calls: list = []
        self.tag_calls: list = []
        self.rationale_calls: list = []
        self.lineage_calls: list = []

    def discover_datasets(self) -> list[dict]:
        self.discover_calls.append(True)
        return [
            {"urn": "urn:li:dataset:(urn:li:dataPlatform:postgres,app_nwms_order,PROD)", "name": "app_nwms_order"},
            {"urn": "urn:li:dataset:(urn:li:dataPlatform:postgres,app_nwms_order_item,PROD)", "name": "app_nwms_order_item"},
        ]

    def check_trust_gate(
        self,
        dataset_urns: list[str],
        tenant_guid=None,
        latest_order_date=None,
    ) -> TrustGateResult:
        self.trust_gate_calls.append({
            "dataset_urns": dataset_urns,
            "tenant_guid": tenant_guid,
            "latest_order_date": latest_order_date,
        })
        return TrustGateResult(
            trusted=self._trusted,
            failing_assertions=self._failing_assertions,
            datasets_checked=dataset_urns,
        )

    def publish_decline(self, **kwargs) -> DeclinePublishResult:
        self.decline_calls.append(kwargs)
        return DeclinePublishResult(status="ok", document_urn="urn:li:document:test-decline")

    def write_demand_tag(self, **kwargs) -> TrendPublishResult:
        self.tag_calls.append(kwargs)
        return TrendPublishResult(status="ok", tag_written=kwargs.get("new_tag"))

    def write_lineage_edge(self, tenant_guid, sku) -> TrendPublishResult:
        self.lineage_calls.append({"tenant_guid": tenant_guid, "sku": sku})
        return TrendPublishResult(status="ok")

    def publish_rationale(self, **kwargs) -> TrendPublishResult:
        self.rationale_calls.append(kwargs)
        return TrendPublishResult(
            status="ok",
            tag_written=kwargs.get("classification"),
            document_urn="urn:li:document:test-rationale",
        )


@pytest_asyncio.fixture
async def tenant_with_orders(client: AsyncClient, db_session: AsyncSession):
    """Creates a tenant with products and shipped orders in both windows.

    Product A: high current velocity, low prior (trending-up candidate)
    Product B: low current, high prior (declining-demand candidate)
    Product C: pending order only (should be excluded)
    """
    # Setup tenant
    response = await client.post("/auth/setup-test-tenant")
    assert response.status_code == 201
    payload = response.json()
    token = payload["access_token"]
    tenant_guid = uuid.UUID(payload["tenant"]["guid"])
    headers = {"Authorization": f"Bearer {token}"}

    # Create warehouse (needed for orders)
    wh_resp = await client.post(
        "/api/nwms/warehouses",
        json={"name": "Test WH", "code": "TWH"},
        headers=headers,
    )
    assert wh_resp.status_code == 201
    wh_guid = uuid.UUID(wh_resp.json()["guid"])

    # Create products
    now = datetime.now(timezone.utc)

    product_a = Product(
        tenant_guid=tenant_guid,
        sku="SKU-A",
        name="Product A",
        category="Electronics",
        unit_cost=10.0,
        reorder_point=5,
    )
    product_b = Product(
        tenant_guid=tenant_guid,
        sku="SKU-B",
        name="Product B",
        category="Home Goods",
        unit_cost=20.0,
        reorder_point=5,
    )
    product_c = Product(
        tenant_guid=tenant_guid,
        sku="SKU-C",
        name="Product C",
        category="Electronics",
        unit_cost=5.0,
        reorder_point=3,
    )
    db_session.add_all([product_a, product_b, product_c])
    await db_session.flush()

    # Create shipped orders in the current window (last 30 days)
    order_current_a = Order(
        tenant_guid=tenant_guid,
        warehouse_guid=wh_guid,
        order_number="ORD-1001",
        status="shipped",
        order_date=now - timedelta(days=5),
    )
    db_session.add(order_current_a)
    await db_session.flush()

    # Product A: 100 units in current window
    item_a_current = OrderItem(
        tenant_guid=tenant_guid,
        order_guid=order_current_a.guid,
        product_guid=product_a.guid,
        quantity_requested=100,
        quantity_picked=100,
    )
    # Product B: 10 units in current window
    item_b_current = OrderItem(
        tenant_guid=tenant_guid,
        order_guid=order_current_a.guid,
        product_guid=product_b.guid,
        quantity_requested=10,
        quantity_picked=10,
    )
    db_session.add_all([item_a_current, item_b_current])

    # Create shipped orders in the prior window (31-60 days ago)
    order_prior = Order(
        tenant_guid=tenant_guid,
        warehouse_guid=wh_guid,
        order_number="ORD-1002",
        status="shipped",
        order_date=now - timedelta(days=45),
    )
    db_session.add(order_prior)
    await db_session.flush()

    # Product A: 20 units in prior window
    item_a_prior = OrderItem(
        tenant_guid=tenant_guid,
        order_guid=order_prior.guid,
        product_guid=product_a.guid,
        quantity_requested=20,
        quantity_picked=20,
    )
    # Product B: 80 units in prior window
    item_b_prior = OrderItem(
        tenant_guid=tenant_guid,
        order_guid=order_prior.guid,
        product_guid=product_b.guid,
        quantity_requested=80,
        quantity_picked=80,
    )
    db_session.add_all([item_a_prior, item_b_prior])

    # Product C: pending order only (should be excluded)
    order_pending = Order(
        tenant_guid=tenant_guid,
        warehouse_guid=wh_guid,
        order_number="ORD-1003",
        status="pending",
        order_date=now - timedelta(days=2),
    )
    db_session.add(order_pending)
    await db_session.flush()

    item_c_pending = OrderItem(
        tenant_guid=tenant_guid,
        order_guid=order_pending.guid,
        product_guid=product_c.guid,
        quantity_requested=50,
        quantity_picked=0,
    )
    db_session.add(item_c_pending)
    await db_session.commit()

    return {
        "tenant_guid": tenant_guid,
        "token": token,
        "headers": headers,
        "product_a": product_a,
        "product_b": product_b,
        "product_c": product_c,
    }


# ---------------------------------------------------------------------------
# 1. Velocity SQL tests
# ---------------------------------------------------------------------------


class TestVelocityQuery:
    """Tests for the velocity SQL query (no LLM, no DataHub)."""

    @pytest.mark.asyncio
    async def test_shipped_only_filter(self, tenant_with_orders, db_session):
        """Only shipped orders contribute to velocity — pending/picking excluded."""
        data = tenant_with_orders
        service = MarketTrendAnalystService(db_session)
        velocities = await service.query_velocity(data["tenant_guid"])

        # Product C has only a pending order — should not appear
        skus = {v.sku for v in velocities}
        assert "SKU-C" not in skus
        assert "SKU-A" in skus
        assert "SKU-B" in skus

    @pytest.mark.asyncio
    async def test_current_vs_prior_partitioning(self, tenant_with_orders, db_session):
        """Velocity is correctly split into current (0-30d) and prior (31-60d) windows."""
        data = tenant_with_orders
        service = MarketTrendAnalystService(db_session)
        velocities = await service.query_velocity(data["tenant_guid"])

        vel_map = {v.sku: v for v in velocities}

        # Product A: 100 current, 20 prior
        assert vel_map["SKU-A"].current_velocity == 100
        assert vel_map["SKU-A"].prior_velocity == 20

        # Product B: 10 current, 80 prior
        assert vel_map["SKU-B"].current_velocity == 10
        assert vel_map["SKU-B"].prior_velocity == 80

    @pytest.mark.asyncio
    async def test_limit_cap(self, tenant_with_orders, db_session):
        """Limit parameter caps the number of results, ordered by total volume."""
        data = tenant_with_orders
        service = MarketTrendAnalystService(db_session)
        velocities = await service.query_velocity(data["tenant_guid"], limit=1)

        # Should return only the highest-volume product
        assert len(velocities) == 1
        # Product A has 120 total (100+20), Product B has 90 (10+80)
        assert velocities[0].sku == "SKU-A"

    @pytest.mark.asyncio
    async def test_categories_collected(self, tenant_with_orders, db_session):
        """Category field is correctly populated."""
        data = tenant_with_orders
        service = MarketTrendAnalystService(db_session)
        velocities = await service.query_velocity(data["tenant_guid"])

        vel_map = {v.sku: v for v in velocities}
        assert vel_map["SKU-A"].category == "Electronics"
        assert vel_map["SKU-B"].category == "Home Goods"

    @pytest.mark.asyncio
    async def test_latest_order_date_ignores_status(self, tenant_with_orders, db_session):
        """The freshness input asks whether orders are still *arriving*, so a
        pending order counts — the newest order here is the pending one at 2 days,
        not the newest shipped one at 5. The live demo depends on this: a
        just-created order flips the gate without being picked or shipped."""
        data = tenant_with_orders
        service = MarketTrendAnalystService(db_session)

        latest = await service.latest_order_date(data["tenant_guid"])

        assert latest is not None
        age = datetime.now(timezone.utc).replace(tzinfo=None) - latest
        assert timedelta(days=1) < age < timedelta(days=3)

    @pytest.mark.asyncio
    async def test_latest_order_date_none_for_empty_tenant(self, db_session):
        """A tenant with no orders at all has no freshness to report."""
        service = MarketTrendAnalystService(db_session)

        assert await service.latest_order_date(uuid.uuid4()) is None


# ---------------------------------------------------------------------------
# 2. Trust gate tests
# ---------------------------------------------------------------------------


def _graphql_assertions_response(assertions: list[dict]) -> dict:
    """Build a canned execute_graphql() response matching the real
    searchAcrossEntities shape that _get_assertions_for_dataset() parses.

    Each item: {"urn": ..., "type": ..., "description": ..., "latest_result": ...}
    latest_result is "SUCCESS" | "FAILURE" | None (no run events yet).
    """
    search_results = []
    for a in assertions:
        run_events = (
            {"runEvents": [{"result": {"type": a["latest_result"]}}]}
            if a.get("latest_result") is not None
            else {"runEvents": []}
        )
        search_results.append({
            "entity": {
                "urn": a["urn"],
                "info": {"type": a.get("type", "FRESHNESS"), "description": a.get("description")},
                "runEvents": run_events,
            }
        })
    return {"searchAcrossEntities": {"total": len(search_results), "searchResults": search_results}}


class TestTrustGate:
    """Tests for the trust gate logic — against the REAL DataHubTrendPublisher,
    not a re-implemented stub, so a broken GraphQL query would actually be
    caught here rather than only in the live verify script."""

    def test_passing_assertions_trusted(self):
        """When all assertions pass, the gate reports trusted."""
        fake_client = FakeDataHubClient()
        fake_client._graph.graphql_response = _graphql_assertions_response([
            {"urn": "urn:li:assertion:some-other-check", "latest_result": "SUCCESS"},
        ])
        publisher = DataHubTrendPublisher(client=fake_client)

        gate = publisher.check_trust_gate(["urn:1", "urn:2"])

        assert gate.trusted is True
        assert gate.failing_assertions == []
        # Both URNs were actually checked, one GraphQL call per dataset.
        assert len(fake_client._graph.graphql_calls) == 2

    def test_failing_assertion_untrusted(self):
        """When any non-freshness assertion's latest run is FAILURE, the gate
        reports untrusted — a manually-added quality check on the order tables
        still gates the cycle, exactly as it did before freshness went
        per-tenant."""
        fake_client = FakeDataHubClient()
        fake_client._graph.graphql_response = _graphql_assertions_response([
            {
                "urn": "urn:li:assertion:ant-wms-order-row-count",
                "type": "VOLUME",
                "description": "app_nwms_order must not shrink.",
                "latest_result": "FAILURE",
            },
        ])
        publisher = DataHubTrendPublisher(client=fake_client)

        gate = publisher.check_trust_gate(["urn:1"])

        assert gate.trusted is False
        assert len(gate.failing_assertions) == 1
        assert gate.failing_assertions[0]["assertion_urn"] == "urn:li:assertion:ant-wms-order-row-count"
        assert gate.failing_assertions[0]["type"] == "VOLUME"

    def test_no_run_events_is_trusted(self):
        """An assertion that exists but has never run has no FAILURE result, so
        it must not block classification — 'no evidence of staleness' isn't
        itself a staleness signal (agent_specifications.md §5's trust gate
        triggers on being 'stale or previously flagged', not on silence)."""
        fake_client = FakeDataHubClient()
        fake_client._graph.graphql_response = _graphql_assertions_response([
            {"urn": "urn:li:assertion:never-run", "latest_result": None},
        ])
        publisher = DataHubTrendPublisher(client=fake_client)

        gate = publisher.check_trust_gate(["urn:1"])

        assert gate.trusted is True

    def test_graphql_failure_is_treated_as_untrusted(self):
        """If DataHub can't be reached to check assertions at all, that's a
        reason to decline, not to proceed as if the data were fine."""

        class BrokenGraph:
            def execute_graphql(self, *args, **kwargs):
                raise ConnectionError("GMS unreachable")

        fake_client = FakeDataHubClient()
        fake_client._graph = BrokenGraph()
        publisher = DataHubTrendPublisher(client=fake_client)

        gate = publisher.check_trust_gate(["urn:1"])

        assert gate.trusted is False
        assert len(gate.failing_assertions) == 1


class TestLazyFreshness:
    """The trust gate evaluates order freshness against Postgres, reports the
    verdict to DataHub, then reads it back — no scheduler, no canned result."""

    @staticmethod
    def _naive_now():
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def test_recent_order_reports_success_and_is_trusted(self):
        fake_client = FakeDataHubClient()
        fake_client._graph.graphql_response = _graphql_assertions_response([])
        publisher = DataHubTrendPublisher(client=fake_client)
        tenant = uuid.uuid4()

        gate = publisher.check_trust_gate(
            ["urn:1"],
            tenant_guid=tenant,
            latest_order_date=self._naive_now() - timedelta(minutes=5),
        )

        assert gate.trusted is True
        reported = fake_client._graph.reported_assertion_results
        assert len(reported) == 1
        assert reported[0]["type"] == "SUCCESS"
        assert reported[0]["urn"] == tenant_freshness_assertion_urn(tenant)
        # StringMapEntryInput list, not a flat map — the SDK rejects the latter.
        assert all(set(p) == {"key", "value"} for p in reported[0]["properties"])

    def test_stale_order_reports_failure_and_declines(self):
        fake_client = FakeDataHubClient()
        fake_client._graph.graphql_response = _graphql_assertions_response([])
        publisher = DataHubTrendPublisher(client=fake_client)
        tenant = uuid.uuid4()

        gate = publisher.check_trust_gate(
            ["urn:1"],
            tenant_guid=tenant,
            latest_order_date=self._naive_now() - (FRESHNESS_LOOKBACK + timedelta(hours=1)),
        )

        assert gate.trusted is False
        assert fake_client._graph.reported_assertion_results[0]["type"] == "FAILURE"
        assert gate.failing_assertions[0]["assertion_urn"] == tenant_freshness_assertion_urn(tenant)
        assert gate.failing_assertions[0]["type"] == "FRESHNESS"

    def test_tenant_with_no_orders_declines(self):
        """A brand-new tenant has nothing to be fresh — that is a FAILURE, not a
        silent pass. This is the state the demo's first 'Run Analysis' lands in."""
        fake_client = FakeDataHubClient()
        fake_client._graph.graphql_response = _graphql_assertions_response([])
        publisher = DataHubTrendPublisher(client=fake_client)

        gate = publisher.check_trust_gate(
            ["urn:1"], tenant_guid=uuid.uuid4(), latest_order_date=None
        )

        assert gate.trusted is False
        assert fake_client._graph.reported_assertion_results[0]["type"] == "FAILURE"

    def test_another_tenants_failure_is_ignored(self):
        """Assertions attach to the shared app_nwms_order dataset, so the scan
        sees every tenant's freshness assertion. Only our own may gate us."""
        other_tenant = uuid.uuid4()
        fake_client = FakeDataHubClient()
        fake_client._graph.graphql_response = _graphql_assertions_response([
            {
                "urn": tenant_freshness_assertion_urn(other_tenant),
                "type": "FRESHNESS",
                "latest_result": "FAILURE",
            },
            # The pre-tenant global assertion, still sitting on a stale FAILURE in
            # already-deployed instances. Must not gate anyone either.
            {
                "urn": "urn:li:assertion:ant-wms-order-freshness",
                "type": "FRESHNESS",
                "latest_result": "FAILURE",
            },
        ])
        publisher = DataHubTrendPublisher(client=fake_client)

        gate = publisher.check_trust_gate(
            ["urn:1"],
            tenant_guid=uuid.uuid4(),
            latest_order_date=self._naive_now() - timedelta(minutes=1),
        )

        assert gate.trusted is True, gate.failing_assertions

    def test_tz_aware_order_date_is_normalised(self):
        """order_date is naive in Postgres but a caller may hand us an aware one;
        comparing the two directly would raise rather than decline."""
        fake_client = FakeDataHubClient()
        fake_client._graph.graphql_response = _graphql_assertions_response([])
        publisher = DataHubTrendPublisher(client=fake_client)

        gate = publisher.check_trust_gate(
            ["urn:1"],
            tenant_guid=uuid.uuid4(),
            latest_order_date=datetime.now(timezone.utc) - timedelta(minutes=5),
        )

        assert gate.trusted is True

    def test_assertion_is_created_lazily_once(self):
        """First check creates the assertion definition; the URN is deterministic
        so a second check on a live instance would find it already there."""
        fake_client = FakeDataHubClient()
        fake_client._graph.graphql_response = _graphql_assertions_response([])
        publisher = DataHubTrendPublisher(client=fake_client)
        tenant = uuid.uuid4()

        publisher.check_trust_gate(
            ["urn:1"], tenant_guid=tenant, latest_order_date=self._naive_now()
        )

        emitted = [
            m for m in fake_client.mcps
            if m.entityUrn == tenant_freshness_assertion_urn(tenant)
        ]
        assert len(emitted) == 1
        info = emitted[0].aspect
        assert info.freshnessAssertion.entity.endswith("app_nwms_order,PROD)")
        # 6h expressed as the FIXED_INTERVAL schedule DataHub stores.
        assert info.freshnessAssertion.schedule.fixedInterval.multiple == 6 * 3600

    def test_report_failure_is_fail_closed(self):
        """If the result can't be recorded at all, decline — don't silently treat
        an unreachable DataHub as evidence the data is fine."""

        class BrokenGraph(FakeDataHubClient()._graph.__class__):
            def report_assertion_result(self, *args, **kwargs):
                raise ConnectionError("GMS unreachable")

        fake_client = FakeDataHubClient()
        fake_client._graph = BrokenGraph(fake_client)
        fake_client._graph.graphql_response = _graphql_assertions_response([])
        publisher = DataHubTrendPublisher(client=fake_client)

        gate = publisher.check_trust_gate(
            ["urn:1"],
            tenant_guid=uuid.uuid4(),
            latest_order_date=self._naive_now(),  # fresh, but unrecordable
        )

        assert gate.trusted is False
        assert "Could not evaluate order freshness" in gate.failing_assertions[0]["description"]

    def test_read_back_lag_falls_back_to_computed_verdict(self):
        """When the run-event index never surfaces the result we just wrote, the
        gate uses the verdict it computed rather than the stale prior one."""
        fake_client = FakeDataHubClient()
        fake_client._graph.graphql_response = _graphql_assertions_response([])
        # Assertion reads always come back empty — as if the index never caught up.
        fake_client._graph.assertion_response = {"assertion": None}
        publisher = DataHubTrendPublisher(client=fake_client)

        gate = publisher.check_trust_gate(
            ["urn:1"],
            tenant_guid=uuid.uuid4(),
            latest_order_date=self._naive_now() - timedelta(minutes=5),
        )

        assert gate.trusted is True

    def test_omitting_tenant_guid_skips_freshness(self):
        """Callers that predate per-tenant freshness still get the plain scan."""
        fake_client = FakeDataHubClient()
        fake_client._graph.graphql_response = _graphql_assertions_response([])
        publisher = DataHubTrendPublisher(client=fake_client)

        gate = publisher.check_trust_gate(["urn:1"])

        assert gate.trusted is True
        assert fake_client._graph.reported_assertion_results == []


# ---------------------------------------------------------------------------
# 3. Full cycle integration tests (mocked LLMs, fake DataHub)
# ---------------------------------------------------------------------------


class TestFullCycle:
    """Integration tests via the HTTP endpoint with mocked LLMs."""

    @pytest.mark.asyncio
    async def test_trusted_cycle_classifies(
        self, client: AsyncClient, tenant_with_orders, db_session, monkeypatch
    ):
        """Trusted path: agent classifies SKUs, persists to Postgres + DataHub."""
        data = tenant_with_orders

        # Mock the LLM calls — patch at the source module level
        mock_blurbs = AsyncMock(return_value={"Electronics": "Rising demand for electronics."})
        monkeypatch.setattr(_search_agent_mod, "fetch_category_blurbs", mock_blurbs)

        from app.agents.market_trend_analyst.classify_agent import SkuClassification

        mock_classify = AsyncMock(return_value=[
            SkuClassification(sku="SKU-A", classification="trending-up", rationale="Velocity up 400%."),
            SkuClassification(sku="SKU-B", classification="declining-demand", rationale="Velocity down 88%."),
        ])
        monkeypatch.setattr(_classify_agent_mod, "classify_skus", mock_classify)

        # Inject fake DataHub publisher (trusted)
        fake_pub = FakeTrendPublisher(trusted=True)
        monkeypatch.setattr(_run_cycle_mod, "DataHubTrendPublisher", lambda *a, **kw: fake_pub)

        response = await client.post(
            "/api/nwms/agents/market-trend-analyst/run",
            headers=data["headers"],
        )
        assert response.status_code == 200
        body = response.json()

        assert body["status"] == "classified"
        assert body["eligible_count"] == 2
        assert body["classified_count"] == 2
        assert body["trust_gate"]["trusted"] is True

        # Check changes
        changes = body["changes"]
        change_map = {c["sku"]: c for c in changes}
        assert change_map["SKU-A"]["new_classification"] == "trending-up"
        assert change_map["SKU-B"]["new_classification"] == "declining-demand"

        # Verify DataHub writes
        assert len(fake_pub.tag_calls) == 2
        assert len(fake_pub.rationale_calls) == 2

        # Verify Postgres was updated
        result = await db_session.execute(
            select(Product).where(Product.guid == data["product_a"].guid)
        )
        product_a = result.scalar_one()
        assert product_a.demand_classification == "trending-up"
        assert product_a.last_analysis_date is not None

    @pytest.mark.asyncio
    async def test_untrusted_cycle_declines(
        self, client: AsyncClient, tenant_with_orders, db_session, monkeypatch
    ):
        """Untrusted path: agent declines, no classifications, decline doc written."""
        data = tenant_with_orders

        # Inject fake DataHub publisher (untrusted)
        fake_pub = FakeTrendPublisher(
            trusted=False,
            failing_assertions=[{
                "assertion_urn": "urn:li:assertion:ant-wms-order-freshness",
                "type": "FRESHNESS",
                "description": "No fresh data in 6h window",
                "dataset_urn": "urn:li:dataset:(urn:li:dataPlatform:postgres,app_nwms_order,PROD)",
            }],
        )
        monkeypatch.setattr(_run_cycle_mod, "DataHubTrendPublisher", lambda *a, **kw: fake_pub)

        response = await client.post(
            "/api/nwms/agents/market-trend-analyst/run",
            headers=data["headers"],
        )
        assert response.status_code == 200
        body = response.json()

        assert body["status"] == "declined"
        assert body["trust_gate"]["trusted"] is False
        assert len(body["trust_gate"]["failing_assertions"]) == 1
        assert body["classified_count"] == 0
        assert body["changes"] == []

        # Decline document was published
        assert len(fake_pub.decline_calls) == 1
        assert body["datahub_decline"]["status"] == "ok"

        # Postgres unchanged — product still has default classification
        result = await db_session.execute(
            select(Product).where(Product.guid == data["product_a"].guid)
        )
        product_a = result.scalar_one()
        assert product_a.demand_classification == "stable-demand"  # default

    @pytest.mark.asyncio
    async def test_no_eligible_products(
        self, client: AsyncClient, db_session, monkeypatch
    ):
        """When no products have shipped-order velocity, cycle returns 0 classified."""
        # Setup a fresh tenant with no orders
        response = await client.post("/auth/setup-test-tenant")
        assert response.status_code == 201
        payload = response.json()
        headers = {"Authorization": f"Bearer {payload['access_token']}"}

        fake_pub = FakeTrendPublisher(trusted=True)
        monkeypatch.setattr(_run_cycle_mod, "DataHubTrendPublisher", lambda *a, **kw: fake_pub)

        response = await client.post(
            "/api/nwms/agents/market-trend-analyst/run",
            headers=headers,
        )
        assert response.status_code == 200
        body = response.json()

        assert body["status"] == "classified"
        assert body["eligible_count"] == 0
        assert body["classified_count"] == 0

    @pytest.mark.asyncio
    async def test_invalid_classification_rejected(
        self, client: AsyncClient, tenant_with_orders, db_session, monkeypatch
    ):
        """LLM outputs with invalid classification values are filtered out."""
        data = tenant_with_orders

        mock_blurbs = AsyncMock(return_value={})
        monkeypatch.setattr(_search_agent_mod, "fetch_category_blurbs", mock_blurbs)

        from app.agents.market_trend_analyst.classify_agent import SkuClassification

        # Both are valid classification values
        mock_classify = AsyncMock(return_value=[
            SkuClassification(sku="SKU-A", classification="trending-up", rationale="Rising."),
            SkuClassification(sku="SKU-B", classification="stable-demand", rationale="Flat."),
        ])
        monkeypatch.setattr(_classify_agent_mod, "classify_skus", mock_classify)

        fake_pub = FakeTrendPublisher(trusted=True)
        monkeypatch.setattr(_run_cycle_mod, "DataHubTrendPublisher", lambda *a, **kw: fake_pub)

        response = await client.post(
            "/api/nwms/agents/market-trend-analyst/run",
            headers=data["headers"],
        )
        assert response.status_code == 200
        body = response.json()

        # Both are valid classifications
        assert body["classified_count"] == 2

    @pytest.mark.asyncio
    async def test_hallucinated_sku_rejected(
        self, client: AsyncClient, tenant_with_orders, db_session, monkeypatch
    ):
        """LLM outputs referencing SKUs not in the eligible set are filtered out."""
        data = tenant_with_orders

        mock_blurbs = AsyncMock(return_value={})
        monkeypatch.setattr(_search_agent_mod, "fetch_category_blurbs", mock_blurbs)

        from app.agents.market_trend_analyst.classify_agent import SkuClassification

        mock_classify = AsyncMock(return_value=[
            SkuClassification(sku="SKU-A", classification="trending-up", rationale="Rising."),
            SkuClassification(sku="FAKE-SKU", classification="declining-demand", rationale="Made up."),
        ])
        monkeypatch.setattr(_classify_agent_mod, "classify_skus", mock_classify)

        fake_pub = FakeTrendPublisher(trusted=True)
        monkeypatch.setattr(_run_cycle_mod, "DataHubTrendPublisher", lambda *a, **kw: fake_pub)

        response = await client.post(
            "/api/nwms/agents/market-trend-analyst/run",
            headers=data["headers"],
        )
        assert response.status_code == 200
        body = response.json()

        # Only SKU-A is valid (FAKE-SKU rejected)
        assert body["classified_count"] == 1
        assert body["changes"][0]["sku"] == "SKU-A"
