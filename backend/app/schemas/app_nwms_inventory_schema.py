import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class InventoryBase(BaseModel):
    product_guid: uuid.UUID
    quantity_on_hand: int = Field(..., ge=0)


class InventoryCreate(InventoryBase):
    batch_guid: uuid.UUID | None = None
    layout_node_location_guid: uuid.UUID | None = None


class InventoryUpdate(BaseModel):
    quantity_on_hand: int | None = Field(default=None, ge=0)
    batch_guid: uuid.UUID | None = None
    layout_node_location_guid: uuid.UUID | None = None


class InventoryResponse(InventoryBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    batch_guid: uuid.UUID | None
    layout_node_location_guid: uuid.UUID | None
    last_movement_date: datetime
    created_date: datetime

    model_config = {"from_attributes": True}
