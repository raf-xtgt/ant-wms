import uuid

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_inventory_batch_model import InventoryBatch
from app.schemas.app_nwms_inventory_batch_schema import InventoryBatchCreate, InventoryBatchUpdate


class DuplicateBatchError(Exception):
    pass


class InventoryBatchService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> InventoryBatch | None:
        result = await self.db.execute(
            select(InventoryBatch).where(
                InventoryBatch.guid == guid, InventoryBatch.tenant_guid == tenant_guid
            )
        )
        return result.scalar_one_or_none()

    async def list_batches(
        self, tenant_guid: uuid.UUID, product_guid: uuid.UUID | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[InventoryBatch], int]:
        query = select(InventoryBatch).where(InventoryBatch.tenant_guid == tenant_guid)
        count_query = select(func.count(InventoryBatch.guid)).where(InventoryBatch.tenant_guid == tenant_guid)

        if product_guid:
            query = query.where(InventoryBatch.product_guid == product_guid)
            count_query = count_query.where(InventoryBatch.product_guid == product_guid)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(InventoryBatch.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: InventoryBatchCreate, tenant_guid: uuid.UUID) -> InventoryBatch:
        batch = InventoryBatch(
            tenant_guid=tenant_guid,
            product_guid=payload.product_guid,
            batch_number=payload.batch_number,
            expiration_date=payload.expiration_date,
            manufactured_date=payload.manufactured_date,
        )
        self.db.add(batch)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateBatchError(
                f"Batch number '{payload.batch_number}' already exists for this tenant"
            ) from exc
        await self.db.refresh(batch)
        return batch

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: InventoryBatchUpdate) -> InventoryBatch | None:
        batch = await self.get_by_guid(guid, tenant_guid)
        if batch is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(batch, field, value)

        await self.db.commit()
        await self.db.refresh(batch)
        return batch

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        batch = await self.get_by_guid(guid, tenant_guid)
        if batch is None:
            return False
        await self.db.delete(batch)
        await self.db.commit()
        return True
