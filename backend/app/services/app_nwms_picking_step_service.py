import uuid

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_picking_step_model import PickingStep
from app.schemas.app_nwms_picking_step_schema import PickingStepCreate, PickingStepUpdate


class PickingStepService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> PickingStep | None:
        result = await self.db.execute(
            select(PickingStep).where(PickingStep.guid == guid, PickingStep.tenant_guid == tenant_guid)
        )
        return result.scalar_one_or_none()

    async def list_steps(
        self, tenant_guid: uuid.UUID, route_guid: uuid.UUID | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[PickingStep], int]:
        query = select(PickingStep).where(PickingStep.tenant_guid == tenant_guid)
        count_query = select(func.count(PickingStep.guid)).where(PickingStep.tenant_guid == tenant_guid)

        if route_guid:
            query = query.where(PickingStep.route_guid == route_guid)
            count_query = count_query.where(PickingStep.route_guid == route_guid)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(PickingStep.step_sequence).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: PickingStepCreate, tenant_guid: uuid.UUID) -> PickingStep:
        step = PickingStep(
            tenant_guid=tenant_guid,
            route_guid=payload.route_guid,
            step_sequence=payload.step_sequence,
            product_guid=payload.product_guid,
            location_guid=payload.location_guid,
            quantity_to_pick=payload.quantity_to_pick,
            quantity_actually_picked=0,
            status="pending",
        )
        self.db.add(step)
        await self.db.commit()
        await self.db.refresh(step)
        return step

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: PickingStepUpdate) -> PickingStep | None:
        step = await self.get_by_guid(guid, tenant_guid)
        if step is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(step, field, value)

        await self.db.commit()
        await self.db.refresh(step)
        return step

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        step = await self.get_by_guid(guid, tenant_guid)
        if step is None:
            return False
        await self.db.delete(step)
        await self.db.commit()
        return True
