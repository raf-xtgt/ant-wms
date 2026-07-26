import uuid

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_grn_model import Grn
from app.schemas.app_nwms_grn_schema import GrnCreate, GrnUpdate


class DuplicateGrnError(Exception):
    pass


class GrnService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> Grn | None:
        result = await self.db.execute(
            select(Grn).where(Grn.guid == guid, Grn.tenant_guid == tenant_guid)
        )
        return result.scalar_one_or_none()

    async def list_grns(
        self, tenant_guid: uuid.UUID, status: str | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[Grn], int]:
        query = select(Grn).where(Grn.tenant_guid == tenant_guid)
        count_query = select(func.count(Grn.guid)).where(Grn.tenant_guid == tenant_guid)

        if status:
            query = query.where(Grn.status == status)
            count_query = count_query.where(Grn.status == status)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(Grn.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: GrnCreate, tenant_guid: uuid.UUID) -> Grn:
        grn = Grn(
            tenant_guid=tenant_guid,
            grn_number=payload.grn_number,
            uploaded_by=payload.uploaded_by,
            warehouse_guid=payload.warehouse_guid,
            status="uploaded",
        )
        self.db.add(grn)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateGrnError(
                f"GRN number '{payload.grn_number}' already exists for this tenant"
            ) from exc
        await self.db.refresh(grn)
        return grn

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: GrnUpdate) -> Grn | None:
        grn = await self.get_by_guid(guid, tenant_guid)
        if grn is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(grn, field, value)

        await self.db.commit()
        await self.db.refresh(grn)
        return grn

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        grn = await self.get_by_guid(guid, tenant_guid)
        if grn is None:
            return False
        await self.db.delete(grn)
        await self.db.commit()
        return True
