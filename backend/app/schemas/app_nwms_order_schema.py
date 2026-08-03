import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class OrderBase(BaseModel):
    order_number: str = Field(..., min_length=1, max_length=100)


class OrderCreate(BaseModel):
    """order_number is deliberately absent — it is server-generated per tenant."""

    warehouse_guid: uuid.UUID
    buyer_entity_guid: uuid.UUID | None = Field(
        default=None, description="The app_nwms_entity_hdr (BUYER) this order ships to"
    )
    channel: str | None = Field(default=None, max_length=100)
    order_date: datetime | None = None


class OrderUpdate(BaseModel):
    channel: str | None = Field(default=None, max_length=100)
    status: str | None = Field(default=None, pattern="^(pending|picking|packed|shipped|cancelled)$")


class OrderResponse(OrderBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    warehouse_guid: uuid.UUID
    buyer_entity_guid: uuid.UUID | None
    channel: str | None
    status: str
    order_date: datetime
    created_date: datetime
    # Resolved by the service rather than mapped on the model — the list view needs
    # a line count and the current route method without fetching either per row.
    item_count: int = 0
    route_generation_method: str | None = None

    model_config = {"from_attributes": True}


class GeneratePickingRouteRequest(BaseModel):
    """'agentic' is accepted by the schema but rejected by the service — the toggle
    exists in the contract before the agent that would serve it does."""

    generation_method: str = Field(default="deterministic", pattern="^(deterministic|agentic)$")


class OrderDiscrepancyItem(BaseModel):
    product_guid: uuid.UUID
    product_sku: str
    product_name: str
    quantity_requested: int
    quantity_picked: int
    delta: int


class OrderDiscrepancyReportResponse(BaseModel):
    has_shortages: bool
    items: list[OrderDiscrepancyItem]
