import uuid

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_shuffle_task_model import ShuffleTask
from app.schemas.app_nwms_shuffle_task_schema import ShuffleTaskCreate, ShuffleTaskUpdate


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
