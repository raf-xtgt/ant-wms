import uuid

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_order_item_model import OrderItem
from app.schemas.app_nwms_order_item_schema import OrderItemCreate, OrderItemUpdate


class OrderItemService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> OrderItem | None:
        result = await self.db.execute(
            select(OrderItem).where(OrderItem.guid == guid, OrderItem.tenant_guid == tenant_guid)
        )
        return result.scalar_one_or_none()

    async def list_items(
        self, tenant_guid: uuid.UUID, order_guid: uuid.UUID | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[OrderItem], int]:
        query = select(OrderItem).where(OrderItem.tenant_guid == tenant_guid)
        count_query = select(func.count(OrderItem.guid)).where(OrderItem.tenant_guid == tenant_guid)

        if order_guid:
            query = query.where(OrderItem.order_guid == order_guid)
            count_query = count_query.where(OrderItem.order_guid == order_guid)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(OrderItem.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: OrderItemCreate, tenant_guid: uuid.UUID) -> OrderItem:
        item = OrderItem(
            tenant_guid=tenant_guid,
            order_guid=payload.order_guid,
            product_guid=payload.product_guid,
            quantity_requested=payload.quantity_requested,
            quantity_picked=0,
        )
        self.db.add(item)
        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: OrderItemUpdate) -> OrderItem | None:
        item = await self.get_by_guid(guid, tenant_guid)
        if item is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(item, field, value)

        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        item = await self.get_by_guid(guid, tenant_guid)
        if item is None:
            return False
        await self.db.delete(item)
        await self.db.commit()
        return True
