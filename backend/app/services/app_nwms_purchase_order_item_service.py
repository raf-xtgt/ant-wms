import uuid

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_product_model import Product
from app.models.app_nwms_purchase_order_item_model import PurchaseOrderItem
from app.models.app_nwms_purchase_order_model import PurchaseOrder
from app.schemas.app_nwms_purchase_order_item_schema import (
    PurchaseOrderItemCreate,
    PurchaseOrderItemUpdate,
)


class PurchaseOrderNotDraftError(Exception):
    pass


class PurchaseOrderItemService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> PurchaseOrderItem | None:
        result = await self.db.execute(
            select(PurchaseOrderItem).where(
                PurchaseOrderItem.guid == guid,
                PurchaseOrderItem.tenant_guid == tenant_guid,
            )
        )
        return result.scalar_one_or_none()

    async def list_items(
        self,
        tenant_guid: uuid.UUID,
        po_guid: uuid.UUID | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[PurchaseOrderItem], int]:
        """Lists line items with their product display fields resolved.

        The table shows SKU and product name; joining them here keeps the detail
        panel to one request per page instead of one per row.
        """
        query = (
            select(PurchaseOrderItem, Product.sku, Product.name)
            .join(Product, PurchaseOrderItem.product_guid == Product.guid)
            .where(PurchaseOrderItem.tenant_guid == tenant_guid)
        )
        count_query = select(func.count(PurchaseOrderItem.guid)).where(
            PurchaseOrderItem.tenant_guid == tenant_guid
        )

        if po_guid:
            query = query.where(PurchaseOrderItem.po_guid == po_guid)
            count_query = count_query.where(PurchaseOrderItem.po_guid == po_guid)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(PurchaseOrderItem.created_date.desc()).offset(skip).limit(limit)
        )

        items: list[PurchaseOrderItem] = []
        for item, sku, name in result.all():
            item.product_sku = sku
            item.product_name = name
            items.append(item)
        return items, total

    async def _get_draft_po(self, po_guid: uuid.UUID, tenant_guid: uuid.UUID) -> PurchaseOrder:
        """Return the parent PO, refusing anything that is no longer a Draft.

        Line items are only editable while the document is open; once finalized
        the PO is the fixed expectation a GRN gets matched against, and editing
        lines under it would retroactively change what a past receipt matched to.
        """
        po_result = await self.db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.guid == po_guid, PurchaseOrder.tenant_guid == tenant_guid
            )
        )
        po = po_result.scalar_one_or_none()
        if po is None:
            raise PurchaseOrderNotDraftError("Purchase order not found for this tenant.")
        if po.doc_status != "DRAFT":
            raise PurchaseOrderNotDraftError(
                f"Purchase order '{po.po_number}' is {po.doc_status}, its line items can no longer be changed"
            )
        return po

    async def create(
        self, payload: PurchaseOrderItemCreate, tenant_guid: uuid.UUID
    ) -> PurchaseOrderItem:
        """Records a PO line item against an open (Draft) purchase order.

        No stock or putaway rows are created here or at PO finalize — a PO is an
        expectation. Those appear only when a linked GRN is finalized.
        """
        await self._get_draft_po(payload.po_guid, tenant_guid)

        item = PurchaseOrderItem(
            tenant_guid=tenant_guid,
            po_guid=payload.po_guid,
            product_guid=payload.product_guid,
            quantity_ordered=payload.quantity_ordered,
            quantity_received=0,
        )
        self.db.add(item)
        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def update(
        self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: PurchaseOrderItemUpdate
    ) -> PurchaseOrderItem | None:
        item = await self.get_by_guid(guid, tenant_guid)
        if item is None:
            return None
        await self._get_draft_po(item.po_guid, tenant_guid)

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
        await self._get_draft_po(item.po_guid, tenant_guid)
        await self.db.delete(item)
        await self.db.commit()
        return True
