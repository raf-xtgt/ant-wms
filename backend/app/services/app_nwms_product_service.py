import uuid

from sqlalchemy import select, func, or_, case
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_product_model import Product
from app.models.app_nwms_inventory_model import Inventory
from app.schemas.app_nwms_product_schema import ProductCreate, ProductUpdate


class DuplicateProductError(Exception):
    pass


class ProductService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _fetch_inventory_aggregates(
        self, tenant_guid: uuid.UUID, product_guids: list[uuid.UUID]
    ) -> dict[uuid.UUID, tuple[int, int]]:
        """Returns {product_guid: (total_on_hand, unassigned_on_hand)} for the given products."""
        if not product_guids:
            return {}

        unassigned_case = case(
            (Inventory.layout_node_location_guid.is_(None), Inventory.quantity_on_hand), else_=0
        )
        query = (
            select(
                Inventory.product_guid,
                func.coalesce(func.sum(Inventory.quantity_on_hand), 0),
                func.coalesce(func.sum(unassigned_case), 0),
            )
            .where(Inventory.tenant_guid == tenant_guid, Inventory.product_guid.in_(product_guids))
            .group_by(Inventory.product_guid)
        )
        result = await self.db.execute(query)
        return {row[0]: (int(row[1]), int(row[2])) for row in result.all()}

    def _apply_aggregates(
        self, products: list[Product], aggregates: dict[uuid.UUID, tuple[int, int]]
    ) -> list[Product]:
        for product in products:
            total, unassigned = aggregates.get(product.guid, (0, 0))
            product.quantity_on_hand = total
            product.quantity_unassigned = unassigned
        return products

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> Product | None:
        result = await self.db.execute(
            select(Product).where(Product.guid == guid, Product.tenant_guid == tenant_guid)
        )
        product = result.scalar_one_or_none()
        if product is not None:
            aggregates = await self._fetch_inventory_aggregates(tenant_guid, [product.guid])
            self._apply_aggregates([product], aggregates)
        return product

    async def list_products(
        self,
        tenant_guid: uuid.UUID,
        category: str | None = None,
        classification: str | None = None,
        search: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[Product], int]:
        query = select(Product).where(Product.tenant_guid == tenant_guid)
        count_query = select(func.count(Product.guid)).where(Product.tenant_guid == tenant_guid)

        if category:
            query = query.where(Product.category == category)
            count_query = count_query.where(Product.category == category)

        if classification:
            query = query.where(Product.demand_classification == classification)
            count_query = count_query.where(Product.demand_classification == classification)

        if search:
            search_filter = or_(Product.sku.ilike(f"%{search}%"), Product.name.ilike(f"%{search}%"))
            query = query.where(search_filter)
            count_query = count_query.where(search_filter)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(Product.created_date).offset(skip).limit(limit)
        )
        products = list(result.scalars())

        aggregates = await self._fetch_inventory_aggregates(tenant_guid, [p.guid for p in products])
        self._apply_aggregates(products, aggregates)

        return products, total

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
        product.quantity_on_hand = 0
        product.quantity_unassigned = 0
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
