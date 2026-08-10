import uuid

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_warehouse_model import Warehouse
from app.schemas.app_nwms_warehouse_schema import WarehouseCreate, WarehouseUpdate


class DuplicateWarehouseError(Exception):
    pass


class WarehouseService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> Warehouse | None:
        result = await self.db.execute(
            select(Warehouse).where(Warehouse.guid == guid, Warehouse.tenant_guid == tenant_guid)
        )
        return result.scalar_one_or_none()

    async def list_warehouses(
        self, tenant_guid: uuid.UUID, skip: int = 0, limit: int = 100
    ) -> tuple[list[Warehouse], int]:
        query = select(Warehouse).where(Warehouse.tenant_guid == tenant_guid)
        count_query = select(func.count(Warehouse.guid)).where(Warehouse.tenant_guid == tenant_guid)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(Warehouse.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: WarehouseCreate, tenant_guid: uuid.UUID) -> Warehouse:
        warehouse = Warehouse(
            tenant_guid=tenant_guid,
            name=payload.name,
            address=payload.address,
            status="active",
        )
        self.db.add(warehouse)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateWarehouseError("Warehouse creation failed due to constraint violation") from exc
        await self.db.refresh(warehouse)
        return warehouse

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: WarehouseUpdate) -> Warehouse | None:
        warehouse = await self.get_by_guid(guid, tenant_guid)
        if warehouse is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(warehouse, field, value)

        await self.db.commit()
        await self.db.refresh(warehouse)
        return warehouse

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        warehouse = await self.get_by_guid(guid, tenant_guid)
        if warehouse is None:
            return False
        await self.db.delete(warehouse)
        await self.db.commit()
        return True
