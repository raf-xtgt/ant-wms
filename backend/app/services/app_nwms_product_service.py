import uuid

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_product_model import Product
from app.schemas.app_nwms_product_schema import ProductCreate, ProductUpdate


class DuplicateProductError(Exception):
    pass


class ProductService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> Product | None:
        result = await self.db.execute(
            select(Product).where(Product.guid == guid, Product.tenant_guid == tenant_guid)
        )
        return result.scalar_one_or_none()

    async def list_products(
        self, tenant_guid: uuid.UUID, category: str | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[Product], int]:
        query = select(Product).where(Product.tenant_guid == tenant_guid)
        count_query = select(func.count(Product.guid)).where(Product.tenant_guid == tenant_guid)

        if category:
            query = query.where(Product.category == category)
            count_query = count_query.where(Product.category == category)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(Product.created_date).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: ProductCreate, tenant_guid: uuid.UUID) -> Product:
        product = Product(
            tenant_guid=tenant_guid,
            sku=payload.sku,
            name=payload.name,
            description=payload.description,
            unit_cost=payload.unit_cost,
            category=payload.category,
            reorder_point=payload.reorder_point,
        )
        self.db.add(product)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateProductError(
                f"Product with SKU '{payload.sku}' already exists for this tenant"
            ) from exc
        await self.db.refresh(product)
        return product

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: ProductUpdate) -> Product | None:
        product = await self.get_by_guid(guid, tenant_guid)
        if product is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(product, field, value)

        await self.db.commit()
        await self.db.refresh(product)
        return product

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        product = await self.get_by_guid(guid, tenant_guid)
        if product is None:
            return False
        await self.db.delete(product)
        await self.db.commit()
        return True
