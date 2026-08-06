"""Orchestration entry point for the Warehouse Optimization Agent.

`run_cycle()` coordinates:
  Step 1 — Pull candidate products (demand-tagged, most recently classified first)
  Step 2 — Per-SKU staleness check via DataHub (lineage timestamp vs assertion history)
  Step 3 — Cross-reference Postgres: current locations, pick-path-cost scoring
  Step 4 — Skip if already has reslot-candidate
  Step 5 — Generate shuffle tasks for mis-slotted stock
  Step 6 — Write reslot-candidate tag + rationale document to DataHub
  LLM    — Narrate each decision (1–3 sentences, deterministic fallback)
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.putaway_planner.suggest_location import (
    ScoringInputs,
    score_candidates,
    _min_distance_to_dispatch,
)
from app.services.datahub_optimization_publisher import (
    DataHubOptimizationPublisher,
)
from app.services.warehouse_optimization_service import (
    CandidateProduct,
    InventoryAtLocation,
    WarehouseOptimizationService,
    compute_priority,
    MAX_PRODUCTS_PER_CYCLE,
)

logger = logging.getLogger(__name__)


@dataclass
class OptimizationCycleResult:
    """Full output of one optimization cycle."""

    status: str  # "optimized" | "no_candidates"
    eligible_count: int = 0
    stale_skipped_count: int = 0
    already_tagged_count: int = 0
    well_placed_count: int = 0
    tasks_created: int = 0
    tasks: list[dict] = field(default_factory=list)
    # Per-SKU detail behind stale_skipped_count — which SKU, why, and the two
    # timestamps that make the verdict checkable. Redundant with the count, but
    # the count is what existing callers assert on.
    stale_skipped: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


async def run_cycle(
    db: AsyncSession,
    tenant_guid: uuid.UUID,
    limit: int | None = None,
    datahub_publisher: DataHubOptimizationPublisher | None = None,
) -> OptimizationCycleResult:
    """Run one full Warehouse Optimization cycle.

    Parameters
    ----------
    db : AsyncSession
        Database session.
    tenant_guid : UUID
        The tenant to optimize.
    limit : int, optional
        Override MAX_PRODUCTS_PER_CYCLE for testing.
    datahub_publisher : DataHubOptimizationPublisher, optional
        Injected for testing; defaults to a real one.
    """
    publisher = datahub_publisher or DataHubOptimizationPublisher()
    effective_limit = limit or MAX_PRODUCTS_PER_CYCLE
    service = WarehouseOptimizationService(db)

    # ------------------------------------------------------------------
    # Step 1: Pull candidate products
    # ------------------------------------------------------------------
    logger.info("Warehouse Optimization: Step 1 — pull candidates (limit=%d)", effective_limit)
    candidates = await service.pull_candidate_products(tenant_guid, limit=effective_limit)
    logger.info("  Found %d candidate products", len(candidates))

    if not candidates:
        return OptimizationCycleResult(status="no_candidates", eligible_count=0)

    result = OptimizationCycleResult(status="optimized", eligible_count=len(candidates))

    for product in candidates:
        # ------------------------------------------------------------------
        # Step 2: Staleness check
        # ------------------------------------------------------------------
        staleness = publisher.check_staleness(tenant_guid, product.sku)
        if staleness.stale:
            logger.info("  SKU %s: stale — %s", product.sku, staleness.reason)
            result.stale_skipped_count += 1
            result.stale_skipped.append({
                "sku": product.sku,
                "reason": staleness.reason,
                "lineage_timestamp_ms": staleness.lineage_timestamp_ms,
                "assertion_failure_after_ms": staleness.assertion_failure_after_ms,
            })
            continue

        # ------------------------------------------------------------------
        # Step 4 (checked before step 3 for efficiency): Skip if already tagged
        # ------------------------------------------------------------------
        if publisher.has_reslot_candidate_tag(tenant_guid, product.sku):
            logger.info("  SKU %s: already has reslot-candidate, skipping", product.sku)
            result.already_tagged_count += 1
            continue

        # ------------------------------------------------------------------
        # Step 3: Cross-reference Postgres — find all located inventory
        # ------------------------------------------------------------------
        inventory_locations = await service.get_inventory_by_location(
            product.product_guid, tenant_guid
        )
        if not inventory_locations:
            # No located inventory for this product — nothing to reslot
            continue

        # Process each (product, from_location) pair
        for inv_loc in inventory_locations:
            await _process_location(
                service=service,
                publisher=publisher,
                product=product,
                inv_loc=inv_loc,
                tenant_guid=tenant_guid,
                db=db,
                result=result,
            )

    # Commit all shuffle tasks created in this cycle
    await db.commit()

    if result.tasks_created == 0 and result.stale_skipped_count == 0 and result.already_tagged_count == 0:
        result.status = "no_candidates"

    return result


async def _process_location(
    *,
    service: WarehouseOptimizationService,
    publisher: DataHubOptimizationPublisher,
    product: CandidateProduct,
    inv_loc: InventoryAtLocation,
    tenant_guid: uuid.UUID,
    db: AsyncSession,
    result: OptimizationCycleResult,
) -> None:
    """Process one (product, from_location) pair: score, detect mis-slot, generate task."""

    # Load scoring context for this warehouse
    candidates_raw, dispatch_points, locations_with_same_product = (
        await service.load_scoring_context(
            warehouse_guid=inv_loc.warehouse_guid,
            tenant_guid=tenant_guid,
            product_guid=product.product_guid,
        )
    )

    if not candidates_raw:
        return

    # Score all candidates using Putaway Planner's exact scoring
    scoring_inputs = ScoringInputs(
        candidates=candidates_raw,
        dispatch_points=dispatch_points,
        locations_with_same_product=locations_with_same_product,
        demand_tag=product.demand_classification,
    )
    ranked = score_candidates(scoring_inputs)
    if not ranked:
        return

    # Find the current location in the ranked list
    current_rank = None
    current_candidate = None
    for i, c in enumerate(ranked):
        if c.location_guid == inv_loc.location_guid:
            current_rank = i
            current_candidate = c
            break

    if current_candidate is None:
        # Current location not in active candidates (may have been deactivated)
        # Treat as mis-slotted with #1 as destination
        best = ranked[0]
    else:
        best = ranked[0]

    # If current location IS the #1-ranked candidate, it's well-placed
    if current_candidate is not None and current_rank == 0:
        result.well_placed_count += 1
        return

    # The product is mis-slotted. Destination = #1 ranked (excluding current if it ties)
    destination = best
    if destination.location_guid == inv_loc.location_guid and len(ranked) > 1:
        destination = ranked[1]

    # If destination is the same as current, nothing to do
    if destination.location_guid == inv_loc.location_guid:
        result.well_placed_count += 1
        return

    # Compute priority
    aging_days = None
    if inv_loc.last_movement_date:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        delta = now - inv_loc.last_movement_date
        aging_days = delta.days

    current_cost = _min_distance_to_dispatch(
        inv_loc.node_x, inv_loc.node_y, dispatch_points
    )
    score_gap = abs(
        (current_candidate.effective_score if current_candidate else current_cost)
        - destination.effective_score
    )
    priority = compute_priority(score_gap=score_gap, aging_days=aging_days)

    # ------------------------------------------------------------------
    # LLM narration (lazy import to avoid loading ADK at module scope)
    # ------------------------------------------------------------------
    from app.agents.warehouse_optimization.narrate_reslot import generate_rationale

    reason = await generate_rationale(
        product_sku=product.sku,
        demand_tag=product.demand_classification,
        from_location_code=inv_loc.location_code,
        to_location_code=destination.location_code,
        from_pick_path_cost=current_cost,
        to_pick_path_cost=destination.raw_distance,
        quantity=inv_loc.total_quantity,
        priority=priority,
        consolidation=destination.has_same_product,
        aging_days=aging_days,
    )

    # ------------------------------------------------------------------
    # Step 5: Create shuffle task
    # ------------------------------------------------------------------
    task = await service.create_shuffle_task(
        tenant_guid=tenant_guid,
        warehouse_guid=inv_loc.warehouse_guid,
        product_guid=product.product_guid,
        from_location_guid=inv_loc.location_guid,
        to_location_guid=destination.location_guid,
        quantity=inv_loc.total_quantity,
        reason=reason,
        priority=priority,
    )

    # ------------------------------------------------------------------
    # Step 6: Write to DataHub — reslot-candidate tag + rationale document
    # ------------------------------------------------------------------
    tag_result = publisher.write_reslot_candidate_tag(
        tenant_guid=tenant_guid,
        sku=product.sku,
        product_name=product.product_name,
        existing_demand_tag=product.demand_classification,
    )
    if tag_result.status == "failed":
        result.errors.append(f"Tag write failed for {product.sku}: {tag_result.error}")

    doc_result = publisher.publish_rationale(
        tenant_guid=tenant_guid,
        task_guid=task.guid,
        sku=product.sku,
        product_name=product.product_name,
        from_location_code=inv_loc.location_code,
        to_location_code=destination.location_code,
        from_pick_path_cost=current_cost,
        to_pick_path_cost=destination.raw_distance,
        demand_tag=product.demand_classification,
        priority=priority,
        reason=reason,
        quantity=inv_loc.total_quantity,
    )
    if doc_result.status == "failed":
        result.errors.append(f"Doc write failed for {product.sku}: {doc_result.error}")

    # The Decision Provenance extension (agent_specifications.md §7): the same
    # decision again, this time as a terminal process node hanging off the
    # classified SKU entity, which is what closes PRD §5.3's lineage chain.
    # Best-effort like the two writes above — a catalog outage must not undo a
    # shuffle task Postgres has already committed.
    process_result = publisher.publish_decision_process(
        tenant_guid=tenant_guid,
        task_guid=task.guid,
        sku=product.sku,
        from_location_code=inv_loc.location_code,
        to_location_code=destination.location_code,
        from_pick_path_cost=current_cost,
        to_pick_path_cost=destination.raw_distance,
        demand_tag=product.demand_classification,
        consolidation_bonus_applied=destination.has_same_product,
        priority=priority,
    )
    if process_result.status == "failed":
        result.errors.append(
            f"Decision process write failed for {product.sku}: {process_result.error}"
        )

    result.tasks_created += 1
    result.tasks.append({
        "task_guid": str(task.guid),
        "sku": product.sku,
        "from_location": inv_loc.location_code,
        "to_location": destination.location_code,
        "quantity": inv_loc.total_quantity,
        "priority": priority,
        "reason": reason,
        "datahub_tag": tag_result.status,
        "datahub_doc": doc_result.status,
        "datahub_process": process_result.status,
    })
