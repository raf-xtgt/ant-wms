import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class OrderItemBase(BaseModel):
    order_guid: uuid.UUID
    product_guid: uuid.UUID
    quantity_requested: int = Field(..., gt=0)


class OrderItemCreate(OrderItemBase):
    pass


class OrderItemUpdate(BaseModel):
    quantity_picked: int | None = Field(default=None, ge=0)


class OrderItemResponse(OrderItemBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    quantity_picked: int
    created_date: datetime

    model_config = {"from_attributes": True}
