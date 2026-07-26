import uuid

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_putaway_task_model import PutawayTask
from app.schemas.app_nwms_putaway_task_schema import PutawayTaskCreate, PutawayTaskUpdate


class PutawayTaskService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> PutawayTask | None:
        result = await self.db.execute(
            select(PutawayTask).where(
                PutawayTask.guid == guid, PutawayTask.tenant_guid == tenant_guid
            )
        )
        return result.scalar_one_or_none()

    async def list_tasks(
        self,
        tenant_guid: uuid.UUID,
        warehouse_guid: uuid.UUID | None = None,
        status: str | None = None,
        source: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[PutawayTask], int]:
        query = select(PutawayTask).where(PutawayTask.tenant_guid == tenant_guid)
        count_query = select(func.count(PutawayTask.guid)).where(PutawayTask.tenant_guid == tenant_guid)

        if warehouse_guid:
            query = query.where(PutawayTask.warehouse_guid == warehouse_guid)
            count_query = count_query.where(PutawayTask.warehouse_guid == warehouse_guid)
        if status:
            query = query.where(PutawayTask.status == status)
            count_query = count_query.where(PutawayTask.status == status)
        if source:
            query = query.where(PutawayTask.source == source)
            count_query = count_query.where(PutawayTask.source == source)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(PutawayTask.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: PutawayTaskCreate, tenant_guid: uuid.UUID) -> PutawayTask:
        task = PutawayTask(
            tenant_guid=tenant_guid,
            warehouse_guid=payload.warehouse_guid,
            product_guid=payload.product_guid,
            batch_guid=payload.batch_guid,
            source=payload.source,
            source_guid=payload.source_guid,
            quantity=payload.quantity,
            suggested_location_guid=payload.suggested_location_guid,
            confirmed_location_guid=payload.confirmed_location_guid,
            ai_confidence=payload.ai_confidence,
            ai_allocation_rationale=payload.ai_allocation_rationale,
            status="pending",
            assigned_user_guid=payload.assigned_user_guid,
        )
        self.db.add(task)
        await self.db.commit()
        await self.db.refresh(task)
        return task

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: PutawayTaskUpdate) -> PutawayTask | None:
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
