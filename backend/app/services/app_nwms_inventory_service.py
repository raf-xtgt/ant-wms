import uuid

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_inventory_model import Inventory
from app.schemas.app_nwms_inventory_schema import InventoryCreate, InventoryUpdate


class InventoryService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> Inventory | None:
        result = await self.db.execute(
            select(Inventory).where(Inventory.guid == guid, Inventory.tenant_guid == tenant_guid)
        )
        return result.scalar_one_or_none()

    async def list_inventory(
        self,
        tenant_guid: uuid.UUID,
        product_guid: uuid.UUID | None = None,
        location_guid: uuid.UUID | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[Inventory], int]:
        query = select(Inventory).where(Inventory.tenant_guid == tenant_guid)
        count_query = select(func.count(Inventory.guid)).where(Inventory.tenant_guid == tenant_guid)

        if product_guid:
            query = query.where(Inventory.product_guid == product_guid)
            count_query = count_query.where(Inventory.product_guid == product_guid)
        if location_guid:
            query = query.where(Inventory.layout_node_location_guid == location_guid)
            count_query = count_query.where(Inventory.layout_node_location_guid == location_guid)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(Inventory.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: InventoryCreate, tenant_guid: uuid.UUID) -> Inventory:
        inventory = Inventory(
            tenant_guid=tenant_guid,
            product_guid=payload.product_guid,
            batch_guid=payload.batch_guid,
            layout_node_location_guid=payload.layout_node_location_guid,
            quantity_on_hand=payload.quantity_on_hand,
        )
        self.db.add(inventory)
        await self.db.commit()
        await self.db.refresh(inventory)
        return inventory

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: InventoryUpdate) -> Inventory | None:
        inventory = await self.get_by_guid(guid, tenant_guid)
        if inventory is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(inventory, field, value)

        await self.db.commit()
        await self.db.refresh(inventory)
        return inventory

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        inventory = await self.get_by_guid(guid, tenant_guid)
        if inventory is None:
            return False
        await self.db.delete(inventory)
        await self.db.commit()
        return True
