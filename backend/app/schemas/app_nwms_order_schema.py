import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class OrderBase(BaseModel):
    order_number: str = Field(..., min_length=1, max_length=100)


class OrderCreate(BaseModel):
    """order_number is deliberately absent — it is server-generated per tenant."""

    warehouse_guid: uuid.UUID
    channel: str | None = Field(default=None, max_length=100)
    order_date: datetime | None = None


class OrderUpdate(BaseModel):
    channel: str | None = Field(default=None, max_length=100)
    status: str | None = Field(default=None, pattern="^(pending|picking|packed|shipped|cancelled)$")


class OrderResponse(OrderBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    warehouse_guid: uuid.UUID
    channel: str | None
    status: str
    order_date: datetime
    created_date: datetime

    model_config = {"from_attributes": True}
