import uuid

from sqlalchemy import select, func, BigInteger
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_order_model import Order
from app.schemas.app_nwms_order_schema import OrderCreate, OrderUpdate


ORDER_NUMBER_START = 10000


class DuplicateOrderError(Exception):
    pass


class OrderService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _next_order_number(self, tenant_guid: uuid.UUID) -> str:
        """Return the next order_number for this tenant ("10000" upwards, no prefix)."""
        result = await self.db.execute(
            select(func.max(func.cast(Order.order_number, BigInteger))).where(
                Order.tenant_guid == tenant_guid,
                Order.order_number.isnot(None),
            )
        )
        current_max = result.scalar_one_or_none()
        if current_max is None:
            current_max = ORDER_NUMBER_START - 1
        return str(current_max + 1)

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> Order | None:
        result = await self.db.execute(
            select(Order).where(Order.guid == guid, Order.tenant_guid == tenant_guid)
        )
        return result.scalar_one_or_none()

    async def list_orders(
        self, tenant_guid: uuid.UUID, status: str | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[Order], int]:
        query = select(Order).where(Order.tenant_guid == tenant_guid)
        count_query = select(func.count(Order.guid)).where(Order.tenant_guid == tenant_guid)

        if status:
            query = query.where(Order.status == status)
            count_query = count_query.where(Order.status == status)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(Order.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: OrderCreate, tenant_guid: uuid.UUID) -> Order:
        order_number = await self._next_order_number(tenant_guid)
        order = Order(
            tenant_guid=tenant_guid,
            warehouse_guid=payload.warehouse_guid,
            order_number=order_number,
            channel=payload.channel,
            status="pending",
        )
        if payload.order_date:
            order.order_date = payload.order_date

        self.db.add(order)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateOrderError(
                f"Order number '{order_number}' already exists for this tenant"
            ) from exc
        await self.db.refresh(order)
        return order

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: OrderUpdate) -> Order | None:
        order = await self.get_by_guid(guid, tenant_guid)
        if order is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(order, field, value)

        await self.db.commit()
        await self.db.refresh(order)
        return order

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        order = await self.get_by_guid(guid, tenant_guid)
        if order is None:
            return False
        await self.db.delete(order)
        await self.db.commit()
        return True
