import uuid

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_entity_hdr_model import EntityHdr
from app.schemas.app_nwms_entity_hdr_schema import EntityHdrCreate, EntityHdrUpdate


class EntityHdrService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> EntityHdr | None:
        result = await self.db.execute(
            select(EntityHdr).where(EntityHdr.guid == guid, EntityHdr.tenant_guid == tenant_guid)
        )
        return result.scalar_one_or_none()

    async def list_entities(
        self,
        tenant_guid: uuid.UUID,
        entity_type: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[EntityHdr], int]:
        query = select(EntityHdr).where(EntityHdr.tenant_guid == tenant_guid)
        count_query = select(func.count(EntityHdr.guid)).where(EntityHdr.tenant_guid == tenant_guid)

        filters = []
        if entity_type:
            filters.append(EntityHdr.entity_type == entity_type)

        for condition in filters:
            query = query.where(condition)
            count_query = count_query.where(condition)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(EntityHdr.created_date).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: EntityHdrCreate, tenant_guid: uuid.UUID) -> EntityHdr:
        entity = EntityHdr(
            tenant_guid=tenant_guid,
            entity_type=payload.entity_type,
            name=payload.name,
            address=payload.address,
            phone=payload.phone,
            email=payload.email,
            status="active",
        )
        self.db.add(entity)
        await self.db.commit()
        await self.db.refresh(entity)
        return entity

    async def update(
        self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: EntityHdrUpdate
    ) -> EntityHdr | None:
        entity = await self.get_by_guid(guid, tenant_guid)
        if entity is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(entity, field, value)

        await self.db.commit()
        await self.db.refresh(entity)
        return entity

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        entity = await self.get_by_guid(guid, tenant_guid)
        if entity is None:
            return False
        await self.db.delete(entity)
        await self.db.commit()
        return True
