import uuid

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.schemas.app_nwms_wh_layout_node_location_schema import (
    WhLayoutNodeLocationCreate,
    WhLayoutNodeLocationUpdate,
)


class DuplicateLocationError(Exception):
    pass


class WhLayoutNodeLocationService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> WhLayoutNodeLocation | None:
        result = await self.db.execute(
            select(WhLayoutNodeLocation).where(
                WhLayoutNodeLocation.guid == guid,
                WhLayoutNodeLocation.tenant_guid == tenant_guid,
            )
        )
        return result.scalar_one_or_none()

    async def list_locations(
        self,
        tenant_guid: uuid.UUID,
        layout_node_guid: uuid.UUID | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[WhLayoutNodeLocation], int]:
        query = select(WhLayoutNodeLocation).where(WhLayoutNodeLocation.tenant_guid == tenant_guid)
        count_query = select(func.count(WhLayoutNodeLocation.guid)).where(
            WhLayoutNodeLocation.tenant_guid == tenant_guid
        )

        if layout_node_guid:
            query = query.where(WhLayoutNodeLocation.layout_node_guid == layout_node_guid)
            count_query = count_query.where(WhLayoutNodeLocation.layout_node_guid == layout_node_guid)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(WhLayoutNodeLocation.created_date).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: WhLayoutNodeLocationCreate, tenant_guid: uuid.UUID) -> WhLayoutNodeLocation:
        location = WhLayoutNodeLocation(
            tenant_guid=tenant_guid,
            layout_node_guid=payload.layout_node_guid,
            location_code=payload.location_code,
            row_code=payload.row_code,
            aisle_code=payload.aisle_code,
            shelf_number=payload.shelf_number,
            bin_number=payload.bin_number,
            qr_code_token=payload.qr_code_token,
            status="active",
        )
        self.db.add(location)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateLocationError(
                f"Location code '{payload.location_code}' or QR token already exists"
            ) from exc
        await self.db.refresh(location)
        return location

    async def update(
        self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: WhLayoutNodeLocationUpdate
    ) -> WhLayoutNodeLocation | None:
        location = await self.get_by_guid(guid, tenant_guid)
        if location is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(location, field, value)

        await self.db.commit()
        await self.db.refresh(location)
        return location

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        location = await self.get_by_guid(guid, tenant_guid)
        if location is None:
            return False
        await self.db.delete(location)
        await self.db.commit()
        return True
