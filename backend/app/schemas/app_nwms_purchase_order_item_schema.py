import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class PurchaseOrderItemBase(BaseModel):
    product_guid: uuid.UUID
    quantity_ordered: int = Field(..., gt=0)


class PurchaseOrderItemCreate(PurchaseOrderItemBase):
    po_guid: uuid.UUID


class PurchaseOrderItemUpdate(BaseModel):
    # product_guid is deliberately absent — a line's product is fixed once created;
    # changing it would silently retarget any GRN line already matched against it.
    # quantity_received is absent too: it is accumulated by the matching step from
    # real receipts, never set by hand.
    quantity_ordered: int | None = Field(default=None, gt=0)


class PurchaseOrderItemResponse(PurchaseOrderItemBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    po_guid: uuid.UUID
    quantity_received: int
    created_date: datetime

    model_config = {"from_attributes": True}


class PurchaseOrderItemListResponse(PurchaseOrderItemResponse):
    """List rows carry the joined display fields the detail table renders.

    Kept separate from PurchaseOrderItemResponse so create/update/get stay a plain
    echo of the row, the way every other resource in the app behaves.
    """

    product_sku: str
    product_name: str
