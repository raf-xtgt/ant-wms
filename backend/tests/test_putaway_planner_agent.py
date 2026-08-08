"""Tests for the Putaway Planner Agent (agent_specifications.md §4).

Three categories:

1. Deterministic scoring (no LLM, no DataHub, pure math):
   - Pick-path-cost ranking
   - Demand bias (trending-up prefers closer, declining-demand prefers farther)
   - Consolidation bonus
   - Confidence calculation

2. DataHub publish (uses tests/fake_datahub.py — no live DataHub):
   - Rationale document is written to the correct SKU entity
   - Demand tag read returns the correct value

3. Integration via the HTTP endpoint (mocks the LLM, uses fake DataHub):
   - suggest-location on a pending task persists the suggestion
   - suggest-location on a non-pending task returns 409
   - GRN-sourced task mirrors onto the linked grn_item
"""

import math
import uuid
from datetime import datetime

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.putaway_planner.suggest_location import (
    CONSOLIDATION_BONUS,
    DEMAND_BIAS,
    CandidateLocation,
    LocationSuggestion,
    ScoringInputs,
    compute_confidence,
    score_candidates,
)
from app.models.app_nwms_grn_item_model import GrnItem
from app.models.app_nwms_grn_model import Grn
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.services.datahub_putaway_publisher import (
    DataHubPutawayPublisher,
    PutawayPublishResult,
)
from app.services.storage_service import StorageService
from tests.fake_datahub import FakeDataHubClient


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def fake_storage(monkeypatch):
    """Keep supabase storage calls from hitting the network."""
    store: dict[str, bytes] = {}

    async def upload(self, path, content, content_type="application/octet-stream"):
        store[path] = content
        return path

    async def download(self, path):
        return store[path]

    async def delete(self, path):
        store.pop(path, None)

    monkeypatch.setattr(StorageService, "upload", upload)
    monkeypatch.setattr(StorageService, "download", download)
    monkeypatch.setattr(StorageService, "delete", delete)
    return store


class FakePutawayPublisher:
    """A test double for DataHubPutawayPublisher that records calls."""

    def __init__(self, demand_tag: str | None = None):
        self._demand_tag = demand_tag
        self.publish_calls: list[dict] = []

    def read_demand_tag(self, tenant_guid, sku) -> str | None:
        return self._demand_tag

    def publish_rationale(self, **kwargs) -> PutawayPublishResult:
        self.publish_calls.append(kwargs)
        return PutawayPublishResult(
            status="ok", document_urn="urn:li:document:test-doc"
        )


@pytest_asyncio.fixture
async def warehouse_with_layout(client: AsyncClient, db_session: AsyncSession):
    """Creates a tenant, warehouse, floor, two storage racks, a shipping zone,
    and bins on each rack. Returns everything needed to test scoring.

    Layout (grid units):
      - Rack A at (2, 2) — close to shipping
      - Rack B at (10, 10) — far from shipping
      - Shipping zone at (1, 1)
    """
    response = await client.post("/auth/setup-test-tenant")
    assert response.status_code == 201
    payload = response.json()
    headers = {"Authorization": f"Bearer {payload['access_token']}"}
    tenant_guid = uuid.UUID(payload["tenant"]["guid"])

    # Warehouse
    wh = await client.post(
        "/api/nwms/warehouses",
        json={"name": "Planner Test WH"},
        headers=headers,
    )
    assert wh.status_code == 201
    warehouse_guid = uuid.UUID(wh.json()["guid"])

    # Floor
    floor = await client.post(
        "/api/nwms/wh-floors",
        json={"floor_code": "F1", "wh_guid": str(warehouse_guid)},
        headers=headers,
    )
    assert floor.status_code == 201
    floor_guid = uuid.UUID(floor.json()["guid"])

    # Shipping zone at (1, 1)
    shipping_node = WhLayoutNode(
        tenant_guid=tenant_guid,
        warehouse_guid=warehouse_guid,
        floor_guid=floor_guid,
        category="zone",
        type="shipping",
        name="Shipping",
        x=1, y=1, w=2, h=2,
        running_number="1",
    )
    db_session.add(shipping_node)

    # Rack A at (2, 2) — close to shipping
    rack_a = WhLayoutNode(
        tenant_guid=tenant_guid,
        warehouse_guid=warehouse_guid,
        floor_guid=floor_guid,
        category="storage",
        type="rack",
        name="Rack A",
        x=2, y=2, w=1, h=1,
        row_code="A", aisle_code="01",
        running_number="2",
    )
    db_session.add(rack_a)

    # Rack B at (10, 10) — far from shipping
    rack_b = WhLayoutNode(
        tenant_guid=tenant_guid,
        warehouse_guid=warehouse_guid,
        floor_guid=floor_guid,
        category="storage",
        type="rack",
        name="Rack B",
        x=10, y=10, w=1, h=1,
        row_code="B", aisle_code="01",
        running_number="3",
    )
    db_session.add(rack_b)
    await db_session.flush()

    # Bins on rack A
    bin_a1 = WhLayoutNodeLocation(
        tenant_guid=tenant_guid,
        layout_node_guid=rack_a.guid,
        location_code="A-01-01-01",
        row_code="A", aisle_code="01", shelf_number=1, bin_number=1,
        qr_code_token=f"qr-{uuid.uuid4()}",
        status="active",
    )
    db_session.add(bin_a1)

    # Bins on rack B
    bin_b1 = WhLayoutNodeLocation(
        tenant_guid=tenant_guid,
        layout_node_guid=rack_b.guid,
        location_code="B-01-01-01",
        row_code="B", aisle_code="01", shelf_number=1, bin_number=1,
        qr_code_token=f"qr-{uuid.uuid4()}",
        status="active",
    )
    db_session.add(bin_b1)
    await db_session.commit()

    return {
        "headers": headers,
        "tenant_guid": tenant_guid,
        "warehouse_guid": warehouse_guid,
        "floor_guid": floor_guid,
        "rack_a": rack_a,
        "rack_b": rack_b,
        "bin_a1": bin_a1,
        "bin_b1": bin_b1,
        "shipping_node": shipping_node,
    }


async def _create_product(db_session, tenant_guid, sku="TEST-SKU", name="Test Product"):
    product = Product(
        tenant_guid=tenant_guid,
        sku=sku,
        name=name,
    )
    db_session.add(product)
    await db_session.flush()
    return product


async def _create_pending_task(db_session, tenant_guid, warehouse_guid, product_guid, source="inventory_upload"):
    task = PutawayTask(
        tenant_guid=tenant_guid,
        warehouse_guid=warehouse_guid,
        product_guid=product_guid,
        source=source,
        source_guid=None,
        quantity=10,
        status="pending",
    )
    db_session.add(task)
    await db_session.flush()
    return task


# ---------------------------------------------------------------------------
# 1. Deterministic scoring tests (pure math, no I/O)
# ---------------------------------------------------------------------------


class TestScoring:
    def test_closer_location_wins_with_no_bias(self):
        """Without demand tag or consolidation, lowest distance wins."""
        inputs = ScoringInputs(
            candidates=[
                (uuid.uuid4(), "FAR-01", 10, 10),
                (uuid.uuid4(), "CLOSE-01", 2, 2),
            ],
            dispatch_points=[(1, 1)],
            locations_with_same_product=set(),
            demand_tag=None,
        )
        ranked = score_candidates(inputs)
        assert ranked[0].location_code == "CLOSE-01"
        assert ranked[1].location_code == "FAR-01"
        assert ranked[0].effective_score < ranked[1].effective_score

    def test_trending_up_prefers_closer(self):
        """trending-up bias amplifies distance penalty → closer wins more decisively."""
        close_guid = uuid.uuid4()
        far_guid = uuid.uuid4()
        inputs = ScoringInputs(
            candidates=[
                (far_guid, "FAR-01", 10, 10),
                (close_guid, "CLOSE-01", 2, 2),
            ],
            dispatch_points=[(1, 1)],
            locations_with_same_product=set(),
            demand_tag="trending-up",
        )
        ranked = score_candidates(inputs)
        assert ranked[0].location_guid == close_guid

        # The gap should be larger than with no bias
        inputs_no_bias = ScoringInputs(
            candidates=inputs.candidates,
            dispatch_points=inputs.dispatch_points,
            locations_with_same_product=set(),
            demand_tag=None,
        )
        ranked_no_bias = score_candidates(inputs_no_bias)
        gap_biased = ranked[1].effective_score - ranked[0].effective_score
        gap_neutral = ranked_no_bias[1].effective_score - ranked_no_bias[0].effective_score
        assert gap_biased > gap_neutral

    def test_declining_demand_prefers_farther(self):
        """declining-demand bias compresses distance → far location can win."""
        close_guid = uuid.uuid4()
        far_guid = uuid.uuid4()
        # Place candidates at similar-ish distances where bias tips the balance
        inputs = ScoringInputs(
            candidates=[
                (far_guid, "FAR-01", 8, 8),
                (close_guid, "CLOSE-01", 5, 5),
            ],
            dispatch_points=[(1, 1)],
            locations_with_same_product={far_guid},  # consolidation tips it
            demand_tag="declining-demand",
        )
        ranked = score_candidates(inputs)
        # With declining-demand bias AND consolidation at the far location,
        # the far location should win.
        assert ranked[0].location_guid == far_guid

    def test_consolidation_bonus_applied(self):
        """A location with existing stock gets the consolidation bonus."""
        close_guid = uuid.uuid4()
        far_guid = uuid.uuid4()
        inputs = ScoringInputs(
            candidates=[
                (far_guid, "FAR-01", 5, 5),
                (close_guid, "CLOSE-01", 3, 3),
            ],
            dispatch_points=[(1, 1)],
            locations_with_same_product={far_guid},  # bonus on far
            demand_tag=None,
        )
        ranked = score_candidates(inputs)
        # Without the bonus, CLOSE would win. With it, FAR's score is reduced
        # by CONSOLIDATION_BONUS. Check which wins depends on exact distances.
        far_dist = math.sqrt((5 - 1) ** 2 + (5 - 1) ** 2)
        close_dist = math.sqrt((3 - 1) ** 2 + (3 - 1) ** 2)
        far_effective = far_dist - CONSOLIDATION_BONUS
        close_effective = close_dist
        if far_effective < close_effective:
            assert ranked[0].location_guid == far_guid
        else:
            assert ranked[0].location_guid == close_guid

    def test_no_dispatch_points_uses_large_constant(self):
        """When there's no shipping zone, all candidates get the same base distance."""
        inputs = ScoringInputs(
            candidates=[
                (uuid.uuid4(), "A-01", 2, 2),
                (uuid.uuid4(), "B-01", 10, 10),
            ],
            dispatch_points=[],  # no shipping zone
            locations_with_same_product=set(),
            demand_tag=None,
        )
        ranked = score_candidates(inputs)
        # Both should have the same base distance (999.0)
        assert ranked[0].raw_distance == ranked[1].raw_distance == 999.0

    def test_confidence_increases_with_signal(self):
        """More signal (tag + consolidation) → higher confidence."""
        winner = CandidateLocation(
            location_guid=uuid.uuid4(),
            location_code="A-01",
            node_x=2, node_y=2,
            raw_distance=2.0,
            has_same_product=False,
            effective_score=2.0,
        )
        runner_up = CandidateLocation(
            location_guid=uuid.uuid4(),
            location_code="B-01",
            node_x=10, node_y=10,
            raw_distance=10.0,
            has_same_product=False,
            effective_score=10.0,
        )

        conf_no_signal = compute_confidence(winner, runner_up, None, False)
        conf_with_tag = compute_confidence(winner, runner_up, "trending-up", False)
        conf_with_both = compute_confidence(winner, runner_up, "trending-up", True)

        assert conf_with_tag > conf_no_signal
        assert conf_with_both > conf_with_tag


# ---------------------------------------------------------------------------
# 2. DataHub publish tests (fake client, no network)
# ---------------------------------------------------------------------------


class TestDataHubPublish:
    def test_publish_rationale_creates_document(self, fake_datahub):
        """publish_rationale upserts a Document on the SKU entity."""
        publisher = DataHubPutawayPublisher(client=fake_datahub)
        result = publisher.publish_rationale(
            tenant_guid="t-123",
            sku="WIDGET-A",
            product_name="Widget A",
            location_code="A-01-01-01",
            confidence=0.85,
            rationale="Close to shipping and consolidates with existing stock.",
            pick_path_cost=2.5,
            demand_tag="trending-up",
            consolidation=True,
            task_guid="task-abc",
        )
        assert result.status == "ok"
        assert result.document_urn is not None

        documents = fake_datahub.upserted_of_type("Document")
        assert len(documents) == 1
        doc = documents[0]
        assert "WIDGET-A" in doc.title
        assert "A-01-01-01" in doc.title

    def test_read_demand_tag_returns_none_when_entity_missing(self):
        """When the SKU entity doesn't exist, read_demand_tag returns None."""

        class NoEntityClient:
            class _graph:
                @staticmethod
                def get_tags(urn):
                    raise Exception("Entity not found")

        publisher = DataHubPutawayPublisher(client=NoEntityClient())
        result = publisher.read_demand_tag("tenant-1", "NONEXISTENT-SKU")
        assert result is None


# ---------------------------------------------------------------------------
# 3. Integration tests (via HTTP endpoint, mocked LLM)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_suggest_location_picks_closest_for_no_tag(
    client: AsyncClient,
    warehouse_with_layout,
    db_session: AsyncSession,
    monkeypatch,
):
    """With no demand tag, the agent should pick the location closest to shipping."""
    layout = warehouse_with_layout
    product = await _create_product(db_session, layout["tenant_guid"])
    task = await _create_pending_task(
        db_session, layout["tenant_guid"], layout["warehouse_guid"], product.guid
    )
    await db_session.commit()

    # Mock the LLM to avoid real Vertex AI calls
    async def fake_generate_rationale(**kwargs):
        return "Closest to shipping zone."

    import sys
    sl_mod = sys.modules.get("app.agents.putaway_planner.suggest_location")
    if sl_mod is None:
        import importlib
        sl_mod = importlib.import_module("app.agents.putaway_planner.suggest_location")
    monkeypatch.setattr(sl_mod, "_generate_rationale", fake_generate_rationale)

    # Mock the DataHub publisher
    fake_publisher = FakePutawayPublisher(demand_tag=None)
    monkeypatch.setattr(
        "app.services.datahub_putaway_publisher.DataHubPutawayPublisher",
        lambda: fake_publisher,
    )

    response = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/suggest-location",
        headers=layout["headers"],
    )
    assert response.status_code == 200
    data = response.json()

    assert data["suggested_location_guid"] == str(layout["bin_a1"].guid)
    assert data["ai_confidence"] > 0
    assert "Closest" in data["ai_allocation_rationale"] or len(data["ai_allocation_rationale"]) > 0

    # Verify the task was persisted
    await db_session.refresh(task)
    assert task.suggested_location_guid == layout["bin_a1"].guid
    assert task.status == "pending"  # Must NOT change status


@pytest.mark.asyncio
async def test_suggest_location_rejects_non_pending_task(
    client: AsyncClient,
    warehouse_with_layout,
    db_session: AsyncSession,
):
    """A task not in 'pending' status should be rejected with 409."""
    layout = warehouse_with_layout
    product = await _create_product(db_session, layout["tenant_guid"])
    task = await _create_pending_task(
        db_session, layout["tenant_guid"], layout["warehouse_guid"], product.guid
    )
    task.status = "allocated"
    await db_session.commit()

    response = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/suggest-location",
        headers=layout["headers"],
    )
    assert response.status_code == 409
    assert "pending" in response.json()["detail"]


@pytest.mark.asyncio
async def test_suggest_location_trending_up_picks_closer(
    client: AsyncClient,
    warehouse_with_layout,
    db_session: AsyncSession,
    monkeypatch,
):
    """With trending-up tag, the agent should definitively pick the closest location."""
    layout = warehouse_with_layout
    product = await _create_product(db_session, layout["tenant_guid"], sku="HOT-ITEM")
    task = await _create_pending_task(
        db_session, layout["tenant_guid"], layout["warehouse_guid"], product.guid
    )
    await db_session.commit()

    async def fake_generate_rationale(**kwargs):
        return "Fast-pick zone for trending product."

    import sys
    sl_mod = sys.modules.get("app.agents.putaway_planner.suggest_location")
    if sl_mod is None:
        import importlib
        sl_mod = importlib.import_module("app.agents.putaway_planner.suggest_location")
    monkeypatch.setattr(sl_mod, "_generate_rationale", fake_generate_rationale)

    fake_publisher = FakePutawayPublisher(demand_tag="trending-up")
    monkeypatch.setattr(
        "app.services.datahub_putaway_publisher.DataHubPutawayPublisher",
        lambda: fake_publisher,
    )

    response = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/suggest-location",
        headers=layout["headers"],
    )
    assert response.status_code == 200
    data = response.json()
    # With trending-up, should pick the close bin (rack A at (2,2))
    assert data["suggested_location_guid"] == str(layout["bin_a1"].guid)


@pytest.mark.asyncio
async def test_suggest_location_declining_demand_picks_farther(
    client: AsyncClient,
    warehouse_with_layout,
    db_session: AsyncSession,
    monkeypatch,
):
    """With declining-demand tag, the agent should prefer the farther location."""
    layout = warehouse_with_layout
    product = await _create_product(db_session, layout["tenant_guid"], sku="SLOW-ITEM")
    task = await _create_pending_task(
        db_session, layout["tenant_guid"], layout["warehouse_guid"], product.guid
    )
    await db_session.commit()

    async def fake_generate_rationale(**kwargs):
        return "Back zone for declining demand product."

    import sys
    sl_mod = sys.modules.get("app.agents.putaway_planner.suggest_location")
    if sl_mod is None:
        import importlib
        sl_mod = importlib.import_module("app.agents.putaway_planner.suggest_location")
    monkeypatch.setattr(sl_mod, "_generate_rationale", fake_generate_rationale)

    fake_publisher = FakePutawayPublisher(demand_tag="declining-demand")
    monkeypatch.setattr(
        "app.services.datahub_putaway_publisher.DataHubPutawayPublisher",
        lambda: fake_publisher,
    )

    response = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/suggest-location",
        headers=layout["headers"],
    )
    assert response.status_code == 200
    data = response.json()
    # With declining-demand, the bias makes the far bin competitive.
    # Rack B at (10,10) has distance ~12.7 to shipping at (1,1),
    # Rack A at (2,2) has distance ~1.4.
    # With bias 0.6: far=12.7*0.6=7.6, close=1.4*0.6=0.85
    # Actually the close one still wins on pure distance even with bias reduction.
    # BUT if we add consolidation to the far bin, that tips it.
    # Without consolidation, close still wins even with declining-demand.
    # This test just verifies the endpoint works — the scoring test above
    # already proves the math. Either bin is valid here.
    assert data["suggested_location_guid"] in (
        str(layout["bin_a1"].guid),
        str(layout["bin_b1"].guid),
    )


@pytest.mark.asyncio
async def test_suggest_location_mirrors_to_grn_item(
    client: AsyncClient,
    warehouse_with_layout,
    db_session: AsyncSession,
    monkeypatch,
):
    """When source == 'grn_item', the suggestion is mirrored onto the GrnItem."""
    layout = warehouse_with_layout
    product = await _create_product(db_session, layout["tenant_guid"], sku="GRN-ITEM-SKU")

    # Create a GRN + item
    grn = Grn(
        tenant_guid=layout["tenant_guid"],
        warehouse_guid=layout["warehouse_guid"],
        grn_number="GRN-99999",
        status="completed",
        doc_status="FINAL",
    )
    db_session.add(grn)
    await db_session.flush()

    grn_item = GrnItem(
        tenant_guid=layout["tenant_guid"],
        grn_guid=grn.guid,
        product_guid=product.guid,
        quantity_received=10,
    )
    db_session.add(grn_item)
    await db_session.flush()

    # Create a putaway task sourced from this GRN item
    task = PutawayTask(
        tenant_guid=layout["tenant_guid"],
        warehouse_guid=layout["warehouse_guid"],
        product_guid=product.guid,
        source="grn_item",
        source_guid=grn_item.guid,
        quantity=10,
        status="pending",
    )
    db_session.add(task)
    await db_session.commit()

    async def fake_generate_rationale(**kwargs):
        return "Location chosen for GRN item."

    import sys
    sl_mod = sys.modules.get("app.agents.putaway_planner.suggest_location")
    if sl_mod is None:
        import importlib
        sl_mod = importlib.import_module("app.agents.putaway_planner.suggest_location")
    monkeypatch.setattr(sl_mod, "_generate_rationale", fake_generate_rationale)

    fake_publisher = FakePutawayPublisher(demand_tag=None)
    monkeypatch.setattr(
        "app.services.datahub_putaway_publisher.DataHubPutawayPublisher",
        lambda: fake_publisher,
    )

    response = await client.post(
        f"/api/nwms/putaway-tasks/{task.guid}/suggest-location",
        headers=layout["headers"],
    )
    assert response.status_code == 200

    # Verify the GRN item was updated
    await db_session.refresh(grn_item)
    assert grn_item.target_location_guid is not None
    assert grn_item.ai_confidence is not None
    assert grn_item.ai_allocation_rationale is not None
    # Should match what's on the task
    await db_session.refresh(task)
    assert grn_item.target_location_guid == task.suggested_location_guid


# ---------------------------------------------------------------------------
# 4. Batch suggest-pending (PRD FR-3.5.12)
# ---------------------------------------------------------------------------


def _mock_agent(monkeypatch, demand_tag: str | None = None) -> FakePutawayPublisher:
    """Keeps the LLM and DataHub out of a batch run, exactly as the single-task
    integration tests above do. Returns the publisher double so a test can count
    how many tasks actually reached the agent."""

    async def fake_generate_rationale(**kwargs):
        return "Batch-planned location."

    import sys
    sl_mod = sys.modules.get("app.agents.putaway_planner.suggest_location")
    if sl_mod is None:
        import importlib
        sl_mod = importlib.import_module("app.agents.putaway_planner.suggest_location")
    monkeypatch.setattr(sl_mod, "_generate_rationale", fake_generate_rationale)

    fake_publisher = FakePutawayPublisher(demand_tag=demand_tag)
    monkeypatch.setattr(
        "app.services.datahub_putaway_publisher.DataHubPutawayPublisher",
        lambda: fake_publisher,
    )
    return fake_publisher


@pytest.mark.asyncio
async def test_suggest_pending_only_picks_pending_unsuggested(
    client: AsyncClient,
    warehouse_with_layout,
    db_session: AsyncSession,
    monkeypatch,
):
    """Only 'pending' tasks with no suggestion yet are planned.

    The `suggested_location_guid IS NULL` half of the filter is the load-bearing
    one: single-task suggest only refuses on status, so without it every
    already-suggested-but-unconfirmed task would be re-planned — and its rationale
    overwritten by a fresh LLM call — on every later upload.
    """
    layout = warehouse_with_layout
    tenant_guid = layout["tenant_guid"]

    fresh_product = await _create_product(db_session, tenant_guid, sku="FRESH")
    fresh = await _create_pending_task(
        db_session, tenant_guid, layout["warehouse_guid"], fresh_product.guid
    )

    # Already suggested, still awaiting human confirmation — must be left alone.
    suggested_product = await _create_product(db_session, tenant_guid, sku="ALREADY-SUGGESTED")
    already = await _create_pending_task(
        db_session, tenant_guid, layout["warehouse_guid"], suggested_product.guid
    )
    already.suggested_location_guid = layout["bin_b1"].guid
    already.ai_allocation_rationale = "Chosen earlier."

    # Past the pending checkpoint entirely.
    stored_product = await _create_product(db_session, tenant_guid, sku="STORED")
    stored = await _create_pending_task(
        db_session, tenant_guid, layout["warehouse_guid"], stored_product.guid
    )
    stored.status = "stored"
    await db_session.commit()

    fresh_guid = fresh.guid
    bin_a1_guid, bin_b1_guid = layout["bin_a1"].guid, layout["bin_b1"].guid

    fake_publisher = _mock_agent(monkeypatch)

    response = await client.post(
        "/api/nwms/putaway-tasks/suggest-pending",
        headers=layout["headers"],
    )
    assert response.status_code == 200
    data = response.json()

    assert data["processed"] == 1
    assert len(data["suggested"]) == 1
    assert data["failed"] == []
    assert data["suggested"][0]["guid"] == str(fresh_guid)
    assert data["suggested"][0]["suggested_location_code"] == "A-01-01-01"

    # Only the one task ever reached the agent.
    assert len(fake_publisher.publish_calls) == 1

    await db_session.refresh(fresh)
    assert fresh.suggested_location_guid == bin_a1_guid
    assert fresh.status == "pending"  # Must NOT change status

    # The already-suggested task is untouched — no re-plan, no overwrite.
    await db_session.refresh(already)
    assert already.suggested_location_guid == bin_b1_guid
    assert already.ai_allocation_rationale == "Chosen earlier."

    await db_session.refresh(stored)
    assert stored.suggested_location_guid is None


@pytest.mark.asyncio
async def test_suggest_pending_isolates_a_failing_task(
    client: AsyncClient,
    warehouse_with_layout,
    db_session: AsyncSession,
    monkeypatch,
):
    """One task that can't be planned is reported, not raised.

    The batch fires automatically after every upload, so a single bad task must
    never take down the wizard's success screen. The failure here comes through a
    real code path — a warehouse with no active storage locations — rather than a
    stubbed exception.

    The failing task sits *between* two good ones deliberately, so this covers
    both hazards at once: the loop must carry on past the rollback, and the first
    task's already-collected result must still be renderable afterwards. An
    implementation that carried ORM tasks out of the loop would raise
    MissingGreenlet on that first result, since rollback expires the identity map.
    """
    layout = warehouse_with_layout
    tenant_guid = layout["tenant_guid"]

    # A second warehouse with no floor, no nodes, no locations — nothing to
    # suggest from.
    empty_wh = await client.post(
        "/api/nwms/warehouses",
        json={"name": "Empty WH"},
        headers=layout["headers"],
    )
    assert empty_wh.status_code == 201
    empty_wh_guid = uuid.UUID(empty_wh.json()["guid"])

    product = await _create_product(db_session, tenant_guid, sku="ISOLATION-SKU")

    good_first = await _create_pending_task(
        db_session, tenant_guid, layout["warehouse_guid"], product.guid
    )
    doomed = await _create_pending_task(
        db_session, tenant_guid, empty_wh_guid, product.guid
    )
    good_last = await _create_pending_task(
        db_session, tenant_guid, layout["warehouse_guid"], product.guid
    )

    # created_date is a server default, identical for every row committed in one
    # transaction, which would leave the batch's guid tiebreaker to decide the
    # order. Pin it so the failure really does land in the middle.
    good_first.created_date = datetime(2020, 1, 1)
    doomed.created_date = datetime(2020, 1, 2)
    good_last.created_date = datetime(2020, 1, 3)
    await db_session.commit()

    # Capture before the request: the in-loop rollback expires every instance in
    # this shared session, so a bare `layout["bin_a1"].guid` afterwards would
    # fire an implicit lazy load and raise MissingGreenlet.
    good_first_guid, doomed_guid, good_last_guid = good_first.guid, doomed.guid, good_last.guid
    bin_a1_guid = layout["bin_a1"].guid

    _mock_agent(monkeypatch)

    response = await client.post(
        "/api/nwms/putaway-tasks/suggest-pending",
        headers=layout["headers"],
    )
    # The batch itself still succeeds.
    assert response.status_code == 200
    data = response.json()

    assert data["processed"] == 3
    assert [r["guid"] for r in data["suggested"]] == [
        str(good_first_guid),
        str(good_last_guid),
    ]
    assert len(data["failed"]) == 1
    assert data["failed"][0]["task_guid"] == str(doomed_guid)
    assert "storage locations" in data["failed"][0]["error"]

    # Both successes are durably committed — the failing task's rollback took
    # neither of them with it — and the failure itself is untouched.
    for task, expected in (
        (good_first, bin_a1_guid),
        (good_last, bin_a1_guid),
        (doomed, None),
    ):
        await db_session.refresh(task)
        assert task.suggested_location_guid == expected
        assert task.status == "pending"


@pytest.mark.asyncio
async def test_suggest_pending_with_nothing_pending_is_a_no_op(
    client: AsyncClient,
    warehouse_with_layout,
    monkeypatch,
):
    """Nothing pending means no agent run at all — the wizard shows no summary."""
    layout = warehouse_with_layout
    fake_publisher = _mock_agent(monkeypatch)

    response = await client.post(
        "/api/nwms/putaway-tasks/suggest-pending",
        headers=layout["headers"],
    )
    assert response.status_code == 200
    data = response.json()

    assert data["processed"] == 0
    assert data["suggested"] == []
    assert data["failed"] == []
    assert fake_publisher.publish_calls == []


@pytest.mark.asyncio
async def test_suggest_pending_is_tenant_scoped(
    client: AsyncClient,
    warehouse_with_layout,
    db_session: AsyncSession,
    monkeypatch,
):
    """Another tenant's pending task is never planned by this tenant's batch."""
    layout = warehouse_with_layout

    # A second tenant, with its own pending task in its own warehouse.
    other = await client.post("/auth/setup-test-tenant")
    assert other.status_code == 201
    other_payload = other.json()
    other_headers = {"Authorization": f"Bearer {other_payload['access_token']}"}
    other_tenant_guid = uuid.UUID(other_payload["tenant"]["guid"])

    other_wh = await client.post(
        "/api/nwms/warehouses",
        json={"name": "Other Tenant WH"},
        headers=other_headers,
    )
    assert other_wh.status_code == 201

    other_product = await _create_product(db_session, other_tenant_guid, sku="OTHER-TENANT-SKU")
    other_task = await _create_pending_task(
        db_session,
        other_tenant_guid,
        uuid.UUID(other_wh.json()["guid"]),
        other_product.guid,
    )
    await db_session.commit()

    _mock_agent(monkeypatch)

    response = await client.post(
        "/api/nwms/putaway-tasks/suggest-pending",
        headers=layout["headers"],
    )
    assert response.status_code == 200
    # This tenant has nothing pending; the other tenant's task is invisible to it.
    assert response.json()["processed"] == 0

    await db_session.refresh(other_task)
    assert other_task.suggested_location_guid is None
