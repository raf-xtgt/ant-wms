import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class GrnCreate(BaseModel):
    """grn_number is deliberately absent — it is server-generated per tenant."""

    uploaded_by: uuid.UUID | None = None
    warehouse_guid: uuid.UUID
    # Optional: linking a PO switches finalize onto the 2-way matching path
    # (agent_specifications.md §9). Omitting it keeps today's off-PO behaviour.
    po_guid: uuid.UUID | None = None


class GrnUpdate(BaseModel):
    """doc_status is deliberately absent — it only moves via POST /grns/{guid}/finalize."""

    status: str | None = Field(default=None, pattern="^(uploaded|processing|completed|cancelled)$")
    warehouse_guid: uuid.UUID | None = None
    po_guid: uuid.UUID | None = None


class GrnResponse(BaseModel):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    grn_number: str
    uploaded_by: uuid.UUID | None
    warehouse_guid: uuid.UUID | None
    po_guid: uuid.UUID | None
    status: str
    doc_status: str
    created_date: datetime
    # Resolved by the service rather than mapped on the model — the list view needs
    # a line count without the client fetching every GRN's items.
    item_count: int = 0

    model_config = {"from_attributes": True}
