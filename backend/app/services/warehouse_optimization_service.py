"""Warehouse Optimization service — candidate pull, mis-slot detection, task generation.

Cross-cutting service (same pattern as market_trend_analyst_service.py) — not tied
to a single table.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_shuffle_task_model import ShuffleTask
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.models.app_nwms_warehouse_model import Warehouse

logger = logging.getLogger(__name__)

MAX_PRODUCTS_PER_CYCLE = 50


@dataclass
class CandidateProduct:
    """A product eligible for optimization evaluation."""

    product_guid: uuid.UUID
    sku: str
    product_name: str
    demand_classification: str
    last_analysis_date: datetime | None


@dataclass
class InventoryAtLocation:
    """Aggregated inventory for one (product, location) pair."""

    location_guid: uuid.UUID
    location_code: str
    warehouse_guid: uuid.UUID
    node_x: int
    node_y: int
    total_quantity: int
    last_movement_date: datetime | None


class WarehouseOptimizationService:
    """Deterministic SQL and task generation for the Warehouse Optimization Agent."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Step 1: Pull candidate products (those with demand tags)
    # ------------------------------------------------------------------

    async def pull_candidate_products(
        self,
        tenant_guid: uuid.UUID,
        limit: int = MAX_PRODUCTS_PER_CYCLE,
    ) -> list[CandidateProduct]:
        """Pull products with a non-default demand classification.

        Ordered by last_analysis_date DESC (most recently classified first).
        Capped at `limit`.
        """
        stmt = (
            select(
                Product.guid,
                Product.sku,
                Product.name,
                Product.demand_classification,
                Product.last_analysis_date,
            )
            .where(
                Product.tenant_guid == tenant_guid,
                Product.demand_classification.in_(["trending-up", "declining-demand", "stable-demand"]),
                # Exclude default 'stable-demand' — only evaluate products that
                # were actually classified (have a last_analysis_date set)
                Product.last_analysis_date.isnot(None),
            )
            .order_by(Product.last_analysis_date.desc())
            .limit(limit)
        )
        result = await self.db.execute(stmt)
        rows = result.all()

        return [
            CandidateProduct(
                product_guid=row.guid,
                sku=row.sku,
                product_name=row.name,
                demand_classification=row.demand_classification,
                last_analysis_date=row.last_analysis_date,
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Step 3: Find located inventory for a product
    # ------------------------------------------------------------------

    async def get_inventory_by_location(
        self,
        product_guid: uuid.UUID,
        tenant_guid: uuid.UUID,
    ) -> list[InventoryAtLocation]:
        """Get aggregated inventory per (product, location) — ignoring batch.

        Only includes located inventory (layout_node_location_guid IS NOT NULL)
        with positive quantity.
        """
        stmt = (
            select(
                Inventory.layout_node_location_guid.label("location_guid"),
                WhLayoutNodeLocation.location_code,
                WhLayoutNode.warehouse_guid,
                WhLayoutNode.x.label("node_x"),
                WhLayoutNode.y.label("node_y"),
                func.sum(Inventory.quantity_on_hand).label("total_quantity"),
                func.max(Inventory.last_movement_date).label("last_movement_date"),
            )
            .join(
                WhLayoutNodeLocation,
                WhLayoutNodeLocation.guid == Inventory.layout_node_location_guid,
            )
            .join(
                WhLayoutNode,
                WhLayoutNode.guid == WhLayoutNodeLocation.layout_node_guid,
            )
            .where(
                Inventory.product_guid == product_guid,
                Inventory.tenant_guid == tenant_guid,
                Inventory.layout_node_location_guid.isnot(None),
                Inventory.quantity_on_hand > 0,
            )
            .group_by(
                Inventory.layout_node_location_guid,
                WhLayoutNodeLocation.location_code,
                WhLayoutNode.warehouse_guid,
                WhLayoutNode.x,
                WhLayoutNode.y,
            )
        )
        result = await self.db.execute(stmt)
        rows = result.all()

        return [
            InventoryAtLocation(
                location_guid=row.location_guid,
                location_code=row.location_code,
                warehouse_guid=row.warehouse_guid,
                node_x=row.node_x,
                node_y=row.node_y,
                total_quantity=row.total_quantity,
                last_movement_date=row.last_movement_date,
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Helper: Load candidate locations + dispatch points for a warehouse
    # ------------------------------------------------------------------

    async def load_scoring_context(
        self,
        warehouse_guid: uuid.UUID,
        tenant_guid: uuid.UUID,
        product_guid: uuid.UUID,
    ) -> tuple[list[tuple[uuid.UUID, str, int, int]], list[tuple[int, int]], set[uuid.UUID]]:
        """Load all active locations, dispatch points, and locations holding
        this product — same queries Putaway Planner's service layer runs.

        Returns: (candidates, dispatch_points, locations_with_same_product)
        """
        # All locations in this warehouse
        loc_stmt = (
            select(
                WhLayoutNodeLocation.guid,
                WhLayoutNodeLocation.location_code,
                WhLayoutNode.x,
                WhLayoutNode.y,
            )
            .join(WhLayoutNode, WhLayoutNode.guid == WhLayoutNodeLocation.layout_node_guid)
            .where(
                WhLayoutNode.warehouse_guid == warehouse_guid,
                WhLayoutNodeLocation.status == "active",
            )
        )
        loc_result = await self.db.execute(loc_stmt)
        candidates = [(r.guid, r.location_code, r.x, r.y) for r in loc_result.all()]

        # Dispatch points (shipping/packing zones)
        dispatch_stmt = (
            select(WhLayoutNode.x, WhLayoutNode.y)
            .where(
                WhLayoutNode.warehouse_guid == warehouse_guid,
                WhLayoutNode.category == "zone",
                WhLayoutNode.type.in_(["shipping", "packing-station"]),
            )
        )
        dispatch_result = await self.db.execute(dispatch_stmt)
        dispatch_points = [(r.x, r.y) for r in dispatch_result.all()]

        # Locations already holding this product
        same_product_stmt = (
            select(Inventory.layout_node_location_guid)
            .where(
                Inventory.product_guid == product_guid,
                Inventory.tenant_guid == tenant_guid,
                Inventory.layout_node_location_guid.isnot(None),
                Inventory.quantity_on_hand > 0,
            )
            .distinct()
        )
        same_result = await self.db.execute(same_product_stmt)
        locations_with_same_product = {r[0] for r in same_result.all()}

        return candidates, dispatch_points, locations_with_same_product

    # ------------------------------------------------------------------
    # Step 5: Create shuffle task
    # ------------------------------------------------------------------

    async def create_shuffle_task(
        self,
        *,
        tenant_guid: uuid.UUID,
        warehouse_guid: uuid.UUID,
        product_guid: uuid.UUID,
        from_location_guid: uuid.UUID,
        to_location_guid: uuid.UUID,
        quantity: int,
        reason: str,
        priority: str,
    ) -> ShuffleTask:
        """Insert a new shuffle task."""
        task = ShuffleTask(
            tenant_guid=tenant_guid,
            warehouse_guid=warehouse_guid,
            product_guid=product_guid,
            from_location_guid=from_location_guid,
            to_location_guid=to_location_guid,
            quantity=quantity,
            reason=reason,
            priority=priority,
            status="pending",
        )
        self.db.add(task)
        await self.db.flush()
        await self.db.refresh(task)
        return task


def compute_priority(
    *,
    score_gap: float,
    aging_days: int | None,
) -> str:
    """Determine priority from score gap and inventory aging.

    Simple, deterministic:
    - Large score gap (>5) OR very old stock (>90 days) → high
    - Medium score gap (>2) OR aging stock (>30 days) → medium
    - Otherwise → low
    """
    aging = aging_days or 0

    if score_gap > 5.0 or aging > 90:
        return "high"
    elif score_gap > 2.0 or aging > 30:
        return "medium"
    else:
        return "low"
