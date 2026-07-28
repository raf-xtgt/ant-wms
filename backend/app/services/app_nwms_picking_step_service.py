import uuid

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_order_item_model import OrderItem
from app.models.app_nwms_picking_route_model import PickingRoute
from app.models.app_nwms_picking_step_model import PickingStep
from app.schemas.app_nwms_picking_step_schema import PickingStepCreate, PickingStepUpdate


class StepAlreadyCompletedError(Exception):
    pass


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

    async def mark_picked(
        self, step_guid: uuid.UUID, tenant_guid: uuid.UUID, quantity_actually_picked: int
    ) -> PickingStep | None:
        """Record what the picker actually took, and close the route if that was the last step.

        A short pick is not a distinct status — the gap between quantity_to_pick and
        quantity_actually_picked is the whole signal, and the discrepancy report reads
        it back off the order lines.
        """
        step = await self.get_by_guid(step_guid, tenant_guid)
        if step is None:
            return None

        # Re-picking a closed step would double-write quantity_picked on the order line.
        if step.status == "completed":
            raise StepAlreadyCompletedError(
                f"Picking step {step.step_sequence} is already completed"
            )

        step.quantity_actually_picked = quantity_actually_picked
        step.status = "completed"

        route_result = await self.db.execute(
            select(PickingRoute).where(
                PickingRoute.guid == step.route_guid,
                PickingRoute.tenant_guid == tenant_guid,
            )
        )
        route = route_result.scalar_one()

        # Route generation creates exactly one step per order line, so the step's
        # product identifies its line unambiguously.
        item_result = await self.db.execute(
            select(OrderItem).where(
                OrderItem.order_guid == route.order_guid,
                OrderItem.product_guid == step.product_guid,
                OrderItem.tenant_guid == tenant_guid,
            )
        )
        item = item_result.scalars().first()
        if item is not None:
            item.quantity_picked = quantity_actually_picked

        await self.db.flush()

        remaining_result = await self.db.execute(
            select(func.count(PickingStep.guid)).where(
                PickingStep.route_guid == step.route_guid,
                PickingStep.tenant_guid == tenant_guid,
                PickingStep.status != "completed",
            )
        )
        route_completed = remaining_result.scalar_one() == 0
        if route_completed:
            route.status = "completed"

        await self.db.commit()
        await self.db.refresh(step)

        # Transient, like GrnService's item_count — the frontend needs to know whether
        # to prompt the Discrepancy Report without a second round trip.
        step.route_completed = route_completed
        return step
