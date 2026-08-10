import uuid

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_grn_item_model import GrnItem
from app.models.app_nwms_grn_model import Grn
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.schemas.app_nwms_grn_item_schema import GrnItemCreate, GrnItemUpdate


class MissingWarehouseError(Exception):
    pass


class GrnNotDraftError(Exception):
    pass


class GrnItemService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> GrnItem | None:
        result = await self.db.execute(
            select(GrnItem).where(GrnItem.guid == guid, GrnItem.tenant_guid == tenant_guid)
        )
        return result.scalar_one_or_none()

    async def list_items(
        self, tenant_guid: uuid.UUID, grn_guid: uuid.UUID | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[GrnItem], int]:
        """Lists line items with their product and location display fields resolved.

        The table shows SKU, product name and location code; joining them here keeps
        the detail panel to one request per page instead of one per row.
        """
        query = (
            select(GrnItem, Product.sku, Product.name, WhLayoutNodeLocation.location_code)
            .join(Product, GrnItem.product_guid == Product.guid)
            .outerjoin(
                WhLayoutNodeLocation,
                GrnItem.target_location_guid == WhLayoutNodeLocation.guid,
            )
            .where(GrnItem.tenant_guid == tenant_guid)
        )
        count_query = select(func.count(GrnItem.guid)).where(GrnItem.tenant_guid == tenant_guid)

        if grn_guid:
            query = query.where(GrnItem.grn_guid == grn_guid)
            count_query = count_query.where(GrnItem.grn_guid == grn_guid)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(GrnItem.created_date.desc()).offset(skip).limit(limit)
        )

        items: list[GrnItem] = []
        for item, sku, name, location_code in result.all():
            item.product_sku = sku
            item.product_name = name
            item.location_code = location_code
            items.append(item)
        return items, total

    async def _get_draft_grn(self, grn_guid: uuid.UUID, tenant_guid: uuid.UUID) -> Grn:
        """Return the parent GRN, refusing anything that is no longer a Draft.

        Line items are only editable while the document is open; once finalized
        its stock and putaway rows exist and editing lines would desync them.
        """
        grn_result = await self.db.execute(
            select(Grn).where(Grn.guid == grn_guid, Grn.tenant_guid == tenant_guid)
        )
        grn = grn_result.scalar_one_or_none()
        if grn is None or grn.warehouse_guid is None:
            raise MissingWarehouseError("GRN has no warehouse set, cannot receive items against it.")
        if grn.doc_status != "DRAFT":
            raise GrnNotDraftError(
                f"GRN '{grn.grn_number}' is {grn.doc_status}, its line items can no longer be changed"
            )
        return grn

    async def create(self, payload: GrnItemCreate, tenant_guid: uuid.UUID) -> GrnItem:
        """Records a GRN line item against an open (Draft) GRN.

        No inventory or putaway rows are created here — those are generated in one
        shot by `GrnService.create_downstream_records()` when the GRN is finalized.
        """
        await self._get_draft_grn(payload.grn_guid, tenant_guid)

        item = GrnItem(
            tenant_guid=tenant_guid,
            grn_guid=payload.grn_guid,
            product_guid=payload.product_guid,
            batch_number=payload.batch_number,
            expiration_date=payload.expiration_date,
            quantity_received=payload.quantity_received,
            quantity_stored=0,
            target_location_guid=payload.target_location_guid,
            ai_confidence=payload.ai_confidence,
            ai_allocation_rationale=payload.ai_allocation_rationale,
        )
        self.db.add(item)
        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: GrnItemUpdate) -> GrnItem | None:
        item = await self.get_by_guid(guid, tenant_guid)
        if item is None:
            return None
        await self._get_draft_grn(item.grn_guid, tenant_guid)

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
        await self._get_draft_grn(item.grn_guid, tenant_guid)
        await self.db.delete(item)
        await self.db.commit()
        return True
