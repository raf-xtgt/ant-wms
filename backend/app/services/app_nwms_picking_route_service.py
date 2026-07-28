import uuid

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_picking_route_model import PickingRoute
from app.schemas.app_nwms_picking_route_schema import PickingRouteCreate, PickingRouteUpdate


class PickingRouteService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> PickingRoute | None:
        result = await self.db.execute(
            select(PickingRoute).where(PickingRoute.guid == guid, PickingRoute.tenant_guid == tenant_guid)
        )
        return result.scalar_one_or_none()

    async def list_routes(
        self, tenant_guid: uuid.UUID, order_guid: uuid.UUID | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[PickingRoute], int]:
        query = select(PickingRoute).where(PickingRoute.tenant_guid == tenant_guid)
        count_query = select(func.count(PickingRoute.guid)).where(PickingRoute.tenant_guid == tenant_guid)

        if order_guid:
            query = query.where(PickingRoute.order_guid == order_guid)
            count_query = count_query.where(PickingRoute.order_guid == order_guid)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(PickingRoute.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: PickingRouteCreate, tenant_guid: uuid.UUID) -> PickingRoute:
        route = PickingRoute(
            tenant_guid=tenant_guid,
            order_guid=payload.order_guid,
            assigned_user_guid=payload.assigned_user_guid,
            status="generated",
            generation_method=payload.generation_method,
            optimized_path_json=payload.optimized_path_json,
        )
        self.db.add(route)
        await self.db.commit()
        await self.db.refresh(route)
        return route

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: PickingRouteUpdate) -> PickingRoute | None:
        route = await self.get_by_guid(guid, tenant_guid)
        if route is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(route, field, value)

        await self.db.commit()
        await self.db.refresh(route)
        return route

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        route = await self.get_by_guid(guid, tenant_guid)
        if route is None:
            return False
        await self.db.delete(route)
        await self.db.commit()
        return True
