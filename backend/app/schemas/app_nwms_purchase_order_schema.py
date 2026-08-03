import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class PurchaseOrderCreate(BaseModel):
    """po_number is deliberately absent — it is server-generated per tenant."""

    supplier_entity_guid: uuid.UUID
    warehouse_guid: uuid.UUID
    created_by: uuid.UUID | None = None


class PurchaseOrderUpdate(BaseModel):
    """doc_status is deliberately absent — it only moves via POST /purchase-orders/{guid}/finalize.

    status is absent too, for a different reason: it is derived from how much of
    the PO has actually been received, recomputed by the matching step on every
    linked GRN finalize. Letting a client set it by hand would let the document
    disagree with its own line items.
    """

    supplier_entity_guid: uuid.UUID | None = None
    warehouse_guid: uuid.UUID | None = None


class PurchaseOrderResponse(BaseModel):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    po_number: str
    supplier_entity_guid: uuid.UUID
    warehouse_guid: uuid.UUID
    status: str
    doc_status: str
    created_by: uuid.UUID | None
    created_date: datetime
    # Resolved by the service rather than mapped on the model — the list view needs
    # a line count without the client fetching every PO's items.
    item_count: int = 0

    model_config = {"from_attributes": True}
