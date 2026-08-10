import uuid

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_wh_floor_model import WhFloor
from app.schemas.app_nwms_wh_floor_schema import WhFloorCreate, WhFloorUpdate


class DuplicateFloorError(Exception):
    pass


class WhFloorService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> WhFloor | None:
        result = await self.db.execute(
            select(WhFloor).where(WhFloor.guid == guid, WhFloor.tenant_guid == tenant_guid)
        )
        return result.scalar_one_or_none()

    async def list_floors(
        self, tenant_guid: uuid.UUID, wh_guid: uuid.UUID | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[WhFloor], int]:
        query = select(WhFloor).where(WhFloor.tenant_guid == tenant_guid)
        count_query = select(func.count(WhFloor.guid)).where(WhFloor.tenant_guid == tenant_guid)

        if wh_guid:
            query = query.where(WhFloor.wh_guid == wh_guid)
            count_query = count_query.where(WhFloor.wh_guid == wh_guid)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(WhFloor.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: WhFloorCreate, tenant_guid: uuid.UUID) -> WhFloor:
        floor = WhFloor(
            wh_guid=payload.wh_guid,
            tenant_guid=tenant_guid,
            floor_code=payload.floor_code,
            grid_width=payload.grid_width,
            grid_height=payload.grid_height,
            status="active",
        )
        self.db.add(floor)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateFloorError(
                f"Floor with code '{payload.floor_code}' already exists in this warehouse"
            ) from exc
        await self.db.refresh(floor)
        return floor

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: WhFloorUpdate) -> WhFloor | None:
        floor = await self.get_by_guid(guid, tenant_guid)
        if floor is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(floor, field, value)

        await self.db.commit()
        await self.db.refresh(floor)
        return floor

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        floor = await self.get_by_guid(guid, tenant_guid)
        if floor is None:
            return False
        await self.db.delete(floor)
        await self.db.commit()
        return True
