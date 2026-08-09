"""Market Trend Analyst service — velocity query and orchestration.

This is the cross-cutting service (like storage_service.py) that owns the
velocity SQL, calls the two LLM agents, and coordinates the DataHub + Postgres
persist step. It does NOT follow the app_nwms_<table>_service.py convention
because it's not owned by a single table.

The service is stateless — constructed per-request with a DB session.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select, and_, case
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_order_model import Order
from app.models.app_nwms_order_item_model import OrderItem
from app.models.app_nwms_product_model import Product

logger = logging.getLogger(__name__)

# Cap the number of eligible products processed per cycle.
MAX_PRODUCTS_PER_CYCLE = 50

# Trailing windows for velocity comparison.
CURRENT_WINDOW_DAYS = 30
PRIOR_WINDOW_DAYS = 30


@dataclass
class SkuVelocity:
    """Per-SKU velocity data extracted from shipped orders."""

    product_guid: uuid.UUID
    sku: str
    product_name: str
    category: str | None
    current_velocity: int  # SUM(quantity_picked) in trailing 30d
    prior_velocity: int  # SUM(quantity_picked) in day 31–60


@dataclass
class ClassifiedSku:
    """A SKU that has been classified by the LLM."""

    sku: str
    classification: str  # trending-up | declining-demand | stable-demand
    rationale: str


@dataclass
class CycleResult:
    """The full output of one agent cycle, returned to the router."""

    status: str  # "classified" | "declined"
    eligible_count: int = 0
    classified_count: int = 0
    skipped_count: int = 0
    trust_gate: Optional[dict] = None
    changes: list[dict] = field(default_factory=list)
    datahub_decline: Optional[dict] = None
    errors: list[str] = field(default_factory=list)


class MarketTrendAnalystService:
    """Orchestrates the Market Trend Analyst agent cycle."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Step 3: Velocity query
    # ------------------------------------------------------------------

    async def query_velocity(
        self,
        tenant_guid: uuid.UUID,
        limit: int = MAX_PRODUCTS_PER_CYCLE,
    ) -> list[SkuVelocity]:
        """Query per-SKU sales velocity from shipped orders.

        Two windows: current (0–30 days back) and prior (31–60 days back).
        Only includes products with nonzero volume in at least one window.
        Caps at `limit` products ordered by total combined volume descending.
        """
        # app_nwms_order.order_date is TIMESTAMP WITHOUT TIME ZONE (naive), so the
        # comparison values must be naive too — a tz-aware datetime here makes
        # asyncpg raise "can't subtract offset-naive and offset-aware datetimes"
        # against real Postgres. SQLite (the test suite's backend) doesn't
        # enforce this distinction, which is why this only surfaces live.
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        current_start = now - timedelta(days=CURRENT_WINDOW_DAYS)
        prior_start = now - timedelta(days=CURRENT_WINDOW_DAYS + PRIOR_WINDOW_DAYS)

        # Subquery: sum quantity_picked per product for shipped orders in each window
        current_qty = func.coalesce(
            func.sum(
                case(
                    (Order.order_date >= current_start, OrderItem.quantity_picked),
                    else_=0,
                )
            ),
            0,
        ).label("current_velocity")

        prior_qty = func.coalesce(
            func.sum(
                case(
                    (
                        and_(
                            Order.order_date >= prior_start,
                            Order.order_date < current_start,
                        ),
                        OrderItem.quantity_picked,
                    ),
                    else_=0,
                )
            ),
            0,
        ).label("prior_velocity")

        total_qty = (current_qty + prior_qty).label("total_volume")

        stmt = (
            select(
                Product.guid.label("product_guid"),
                Product.sku,
                Product.name.label("product_name"),
                Product.category,
                current_qty,
                prior_qty,
                total_qty,
            )
            .join(OrderItem, OrderItem.product_guid == Product.guid)
            .join(Order, Order.guid == OrderItem.order_guid)
            .where(
                Order.tenant_guid == tenant_guid,
                Product.tenant_guid == tenant_guid,
                Order.status == "shipped",
                Order.order_date >= prior_start,
            )
            .group_by(Product.guid, Product.sku, Product.name, Product.category)
            .having((current_qty + prior_qty) > 0)
            .order_by(total_qty.desc())
            .limit(limit)
        )

        result = await self.db.execute(stmt)
        rows = result.all()

        return [
            SkuVelocity(
                product_guid=row.product_guid,
                sku=row.sku,
                product_name=row.product_name,
                category=row.category,
                current_velocity=int(row.current_velocity),
                prior_velocity=int(row.prior_velocity),
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Step 2 (Postgres side): Freshness input for the trust gate
    # ------------------------------------------------------------------

    async def latest_order_date(self, tenant_guid: uuid.UUID) -> Optional[datetime]:
        """The newest order_date this tenant has, or None if it has no orders.

        Deliberately unfiltered by status: the freshness assertion asks whether
        orders are still *arriving*, which a pending order answers just as well as
        a shipped one. (The live demo leans on this — a brand-new order placed via
        Fulfillment flips the gate without needing to be picked or shipped.)
        """
        stmt = select(func.max(Order.order_date)).where(
            Order.tenant_guid == tenant_guid
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    # ------------------------------------------------------------------
    # Step 4 (Postgres side): Update product demand columns
    # ------------------------------------------------------------------

    async def persist_classifications(
        self,
        tenant_guid: uuid.UUID,
        velocities: list[SkuVelocity],
        classifications: list[ClassifiedSku],
    ) -> int:
        """Update demand_classification, demand_rationale, last_analysis_date
        on app_nwms_product for every classified SKU.

        Returns the count of rows updated.
        """
        # Build a lookup: sku → ClassifiedSku
        classified_map = {c.sku: c for c in classifications}
        # Build a lookup: sku → product_guid
        guid_map = {v.sku: v.product_guid for v in velocities}

        updated = 0
        # Product.last_analysis_date is also a naive TIMESTAMP column — same
        # reasoning as query_velocity()'s `now` above.
        now = datetime.now(timezone.utc).replace(tzinfo=None)

        for sku, classification in classified_map.items():
            product_guid = guid_map.get(sku)
            if product_guid is None:
                continue

            result = await self.db.execute(
                select(Product).where(
                    Product.guid == product_guid,
                    Product.tenant_guid == tenant_guid,
                )
            )
            product = result.scalar_one_or_none()
            if product is None:
                continue

            product.demand_classification = classification.classification
            product.demand_rationale = classification.rationale
            product.last_analysis_date = now
            updated += 1

        await self.db.commit()
        return updated
