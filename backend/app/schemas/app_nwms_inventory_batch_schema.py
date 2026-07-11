import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class InventoryBatchBase(BaseModel):
    batch_number: str = Field(..., min_length=1, max_length=100)
    product_guid: uuid.UUID


class InventoryBatchCreate(InventoryBatchBase):
    expiration_date: datetime | None = None
    manufactured_date: datetime | None = None


class InventoryBatchUpdate(BaseModel):
    expiration_date: datetime | None = None
    manufactured_date: datetime | None = None


class InventoryBatchResponse(InventoryBatchBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    expiration_date: datetime | None
    manufactured_date: datetime | None
    created_date: datetime

    model_config = {"from_attributes": True}
