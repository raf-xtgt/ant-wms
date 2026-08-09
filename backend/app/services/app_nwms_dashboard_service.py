import uuid
from datetime import datetime

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_data_import_job_model import DataImportJob
from app.models.app_nwms_grn_import_job_model import GrnImportJob
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_order_model import Order
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.models.app_nwms_shuffle_task_model import ShuffleTask
from app.schemas.app_nwms_dashboard_schema import (
    AgentSnapshot,
    DashboardSummaryResponse,
    InventoryHealth,
    OrderFunnel,
)
# The display names the audit trail already uses. Imported rather than
# re-spelled so the two features can never disagree on what an agent is called.
from app.services.app_nwms_audit_trail_service import (
    DATA_ENGINEER,
    MARKET_TREND_ANALYST,
    PUTAWAY_PLANNER,
    WAREHOUSE_OPTIMIZATION,
)

# The funnel stages, in the order stock actually moves through them.
FUNNEL_STATUSES = ("pending", "picking", "packed", "shipped")

# A putaway task only counts as work the planner finished once it is on a shelf.
PUTAWAY_DONE_STATUSES = ("stored", "completed")


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


class DashboardService:
    """Read-only aggregation across every domain, for the landing page.

    Owns no transaction — nothing here writes. Every query is tenant-scoped and
    returns a single row, so the whole summary is a handful of round trips
    rather than a per-tile fan-out from the frontend.
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_summary(self, tenant_guid: uuid.UUID) -> DashboardSummaryResponse:
        return DashboardSummaryResponse(
            inventory_health=await self._inventory_health(tenant_guid),
            order_funnel=await self._order_funnel(tenant_guid),
            agents=await self._agents(tenant_guid),
            inventory_value=await self._inventory_value(tenant_guid),
        )

    async def _inventory_health(self, tenant_guid: uuid.UUID) -> InventoryHealth:
        # The join has to be an OUTER join and the tenant filter on inventory has
        # to sit in the ON clause: a product with no inventory rows at all is the
        # single most under-stocked thing in the warehouse, and an inner join (or
        # a tenant predicate in the WHERE) would silently drop it from both the
        # SKU count and the low-stock count.
        totals = (
            select(
                Product.guid.label("guid"),
                func.coalesce(func.sum(Inventory.quantity_on_hand), 0).label("qty"),
                Product.reorder_point.label("reorder_point"),
            )
            .outerjoin(
                Inventory,
                and_(
                    Inventory.product_guid == Product.guid,
                    Inventory.tenant_guid == tenant_guid,
                ),
            )
            .where(Product.tenant_guid == tenant_guid)
            .group_by(Product.guid, Product.reorder_point)
            .subquery()
        )

        result = await self.db.execute(
            select(
                func.count().label("total_skus"),
                func.count()
                .filter(totals.c.qty < totals.c.reorder_point)
                .label("low_stock_count"),
            ).select_from(totals)
        )
        row = result.one()
        return InventoryHealth(total_skus=row.total_skus, low_stock_count=row.low_stock_count)

    async def _order_funnel(self, tenant_guid: uuid.UUID) -> OrderFunnel:
        result = await self.db.execute(
            select(
                *[
                    func.count().filter(Order.status == status).label(status)
                    for status in FUNNEL_STATUSES
                ]
            ).where(Order.tenant_guid == tenant_guid)
        )
        row = result.one()
        return OrderFunnel(
            pending=row.pending, picking=row.picking, packed=row.packed, shipped=row.shipped
        )

    async def _agents(self, tenant_guid: uuid.UUID) -> list[AgentSnapshot]:
        """One entry per agent, in the order they hand off to each other."""
        return [
            await self._data_engineer(tenant_guid),
            await self._putaway_planner(tenant_guid),
            await self._market_trend_analyst(tenant_guid),
            await self._warehouse_optimization(tenant_guid),
        ]

    async def _data_engineer(self, tenant_guid: uuid.UUID) -> AgentSnapshot:
        # The agent runs on both import wizards, and they are separate tables, so
        # its activity is the union of the two. Combining the maxima in Python
        # rather than in SQL keeps the "one side is empty" case free.
        counts: list[int] = []
        timestamps: list[datetime] = []
        for model in (DataImportJob, GrnImportJob):
            result = await self.db.execute(
                select(func.count(), func.max(model.created_date)).where(
                    model.tenant_guid == tenant_guid
                )
            )
            count, last = result.one()
            counts.append(count)
            if last is not None:
                timestamps.append(last)

        total = sum(counts)
        return AgentSnapshot(
            key="data_engineer",
            name=DATA_ENGINEER,
            last_active=max(timestamps) if timestamps else None,
            headline=(
                f"{_plural(total, 'import')} completed" if total else "No imports yet"
            ),
        )

    async def _putaway_planner(self, tenant_guid: uuid.UUID) -> AgentSnapshot:
        result = await self.db.execute(
            select(
                func.count().filter(PutawayTask.status == "pending"),
                func.max(PutawayTask.updated_date).filter(
                    PutawayTask.status.in_(PUTAWAY_DONE_STATUSES)
                ),
            ).where(PutawayTask.tenant_guid == tenant_guid)
        )
        pending, last_active = result.one()
        return AgentSnapshot(
            key="putaway_planner",
            name=PUTAWAY_PLANNER,
            last_active=last_active,
            headline=(
                f"{_plural(pending, 'task')} awaiting placement"
                if pending
                else "No tasks awaiting placement"
            ),
        )

    async def _market_trend_analyst(self, tenant_guid: uuid.UUID) -> AgentSnapshot:
        result = await self.db.execute(
            select(
                func.count().filter(Product.last_analysis_date.is_not(None)),
                func.max(Product.last_analysis_date),
            ).where(Product.tenant_guid == tenant_guid)
        )
        classified, last_active = result.one()
        return AgentSnapshot(
            key="market_trend_analyst",
            name=MARKET_TREND_ANALYST,
            last_active=last_active,
            headline=(
                f"{_plural(classified, 'SKU')} classified"
                if classified
                else "No SKUs classified yet"
            ),
        )

    async def _warehouse_optimization(self, tenant_guid: uuid.UUID) -> AgentSnapshot:
        result = await self.db.execute(
            select(
                func.count().filter(ShuffleTask.status == "pending"),
                func.max(ShuffleTask.created_date),
            ).where(ShuffleTask.tenant_guid == tenant_guid)
        )
        pending, last_active = result.one()
        return AgentSnapshot(
            key="warehouse_optimization",
            name=WAREHOUSE_OPTIMIZATION,
            last_active=last_active,
            headline=(
                f"{_plural(pending, 'reslot task')} pending"
                if pending
                else "No reslot tasks pending"
            ),
        )

    async def _inventory_value(self, tenant_guid: uuid.UUID) -> float:
        result = await self.db.execute(
            select(
                func.coalesce(func.sum(Inventory.quantity_on_hand * Product.unit_cost), 0)
            )
            .join(Product, Product.guid == Inventory.product_guid)
            .where(Inventory.tenant_guid == tenant_guid)
        )
        return float(result.scalar_one())
