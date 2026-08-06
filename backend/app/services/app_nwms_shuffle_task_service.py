import uuid

from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.app_nwms_product_model import Product
from app.models.app_nwms_shuffle_task_model import ShuffleTask
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.schemas.app_nwms_shuffle_task_schema import (
    ShuffleTaskBoardItem,
    ShuffleTaskCreate,
    ShuffleTaskUpdate,
)

# Statuses that still need someone to act on them, folded into one tile.
OPEN_STATUSES = ("pending", "in-progress")


class ShuffleTaskService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> ShuffleTask | None:
        result = await self.db.execute(
            select(ShuffleTask).where(
                ShuffleTask.guid == guid, ShuffleTask.tenant_guid == tenant_guid
            )
        )
        return result.scalar_one_or_none()

    async def list_tasks(
        self,
        tenant_guid: uuid.UUID,
        warehouse_guid: uuid.UUID | None = None,
        status: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[ShuffleTask], int]:
        query = select(ShuffleTask).where(ShuffleTask.tenant_guid == tenant_guid)
        count_query = select(func.count(ShuffleTask.guid)).where(ShuffleTask.tenant_guid == tenant_guid)

        if warehouse_guid:
            query = query.where(ShuffleTask.warehouse_guid == warehouse_guid)
            count_query = count_query.where(ShuffleTask.warehouse_guid == warehouse_guid)
        if status:
            query = query.where(ShuffleTask.status == status)
            count_query = count_query.where(ShuffleTask.status == status)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(ShuffleTask.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def get_board(
        self,
        tenant_guid: uuid.UUID,
        warehouse_guid: uuid.UUID | None = None,
        status: str | None = None,
        search: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> dict:
        """Returns one page of board rows plus whole-result-set status counts.

        Product and location display fields are joined in so the board doesn't
        have to resolve them per row.

        `status` deliberately narrows the page but NOT the counts: the tiles are
        status facets, so filtering to one status must not zero out the other
        three. Every other filter runs through the shared closure for both
        queries so the page and the counts can't drift apart.
        """
        FromLoc = aliased(WhLayoutNodeLocation)
        ToLoc = aliased(WhLayoutNodeLocation)

        def apply_filters(stmt, *, include_status: bool = True):
            stmt = stmt.where(ShuffleTask.tenant_guid == tenant_guid)
            if warehouse_guid:
                stmt = stmt.where(ShuffleTask.warehouse_guid == warehouse_guid)
            if status and include_status:
                stmt = stmt.where(ShuffleTask.status == status)
            if search:
                pattern = f"%{search}%"
                stmt = stmt.where(
                    or_(Product.sku.ilike(pattern), Product.name.ilike(pattern))
                )
            return stmt

        query = (
            apply_filters(
                select(
                    ShuffleTask,
                    Product.sku,
                    Product.name,
                    FromLoc.location_code,
                    ToLoc.location_code,
                )
                .join(Product, Product.guid == ShuffleTask.product_guid)
                .join(FromLoc, FromLoc.guid == ShuffleTask.from_location_guid)
                .join(ToLoc, ToLoc.guid == ShuffleTask.to_location_guid)
            )
            .order_by(ShuffleTask.created_date.desc())
            .offset(skip)
            .limit(limit)
        )

        # Every tally comes back on a single row via FILTER, so no GROUP BY and
        # no second round trip. `filtered_total` is the one column that honours
        # the status filter — it's what paginates the page above; the rest span
        # every status. Product is joined unconditionally to keep the counts over
        # exactly the same row set as the page.
        filtered_total = (
            func.count().filter(ShuffleTask.status == status) if status else func.count()
        )
        counts_query = apply_filters(
            select(
                filtered_total.label("filtered_total"),
                func.count().label("total"),
                func.count().filter(ShuffleTask.status.in_(OPEN_STATUSES)).label("open"),
                func.count().filter(ShuffleTask.status == "completed").label("completed"),
                func.count().filter(ShuffleTask.status == "cancelled").label("cancelled"),
            )
            .select_from(ShuffleTask)
            .join(Product, Product.guid == ShuffleTask.product_guid),
            include_status=False,
        )

        result = await self.db.execute(query)
        rows = result.all()

        counts_result = await self.db.execute(counts_query)
        counts_row = counts_result.one()

        items = [
            ShuffleTaskBoardItem(
                guid=task.guid,
                tenant_guid=task.tenant_guid,
                warehouse_guid=task.warehouse_guid,
                product_guid=task.product_guid,
                batch_guid=task.batch_guid,
                from_location_guid=task.from_location_guid,
                to_location_guid=task.to_location_guid,
                quantity=task.quantity,
                reason=task.reason,
                priority=task.priority,
                status=task.status,
                assigned_user_guid=task.assigned_user_guid,
                created_date=task.created_date,
                updated_date=task.updated_date,
                product_sku=product_sku,
                product_name=product_name,
                from_location_code=from_location_code,
                to_location_code=to_location_code,
            )
            for (
                task,
                product_sku,
                product_name,
                from_location_code,
                to_location_code,
            ) in rows
        ]

        return {
            "items": items,
            "total": counts_row.filtered_total,
            "counts": {
                "total": counts_row.total,
                "open": counts_row.open,
                "completed": counts_row.completed,
                "cancelled": counts_row.cancelled,
            },
        }

    async def create(self, payload: ShuffleTaskCreate, tenant_guid: uuid.UUID) -> ShuffleTask:
        task = ShuffleTask(
            tenant_guid=tenant_guid,
            warehouse_guid=payload.warehouse_guid,
            product_guid=payload.product_guid,
            batch_guid=payload.batch_guid,
            from_location_guid=payload.from_location_guid,
            to_location_guid=payload.to_location_guid,
            quantity=payload.quantity,
            reason=payload.reason,
            priority=payload.priority,
            status="pending",
            assigned_user_guid=payload.assigned_user_guid,
        )
        self.db.add(task)
        await self.db.commit()
        await self.db.refresh(task)
        return task

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: ShuffleTaskUpdate) -> ShuffleTask | None:
        task = await self.get_by_guid(guid, tenant_guid)
        if task is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(task, field, value)

        await self.db.commit()
        await self.db.refresh(task)
        return task

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        task = await self.get_by_guid(guid, tenant_guid)
        if task is None:
            return False
        await self.db.delete(task)
        await self.db.commit()
        return True
