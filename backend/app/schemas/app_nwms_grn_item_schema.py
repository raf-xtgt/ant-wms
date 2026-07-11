import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class GrnItemBase(BaseModel):
    product_guid: uuid.UUID
    quantity_received: int = Field(..., gt=0)


class GrnItemCreate(GrnItemBase):
    grn_guid: uuid.UUID
    batch_number: str | None = Field(default=None, max_length=100)
    expiration_date: datetime | None = None
    target_location_guid: uuid.UUID | None = None
    ai_confidence: float | None = Field(default=None, ge=0, le=100)
    ai_allocation_rationale: str | None = None


class GrnItemUpdate(BaseModel):
    quantity_stored: int | None = Field(default=None, ge=0)
    target_location_guid: uuid.UUID | None = None
    ai_confidence: float | None = Field(default=None, ge=0, le=100)
    ai_allocation_rationale: str | None = None


class GrnItemResponse(GrnItemBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    grn_guid: uuid.UUID
    batch_number: str | None
    expiration_date: datetime | None
    quantity_stored: int
    target_location_guid: uuid.UUID | None
    ai_confidence: float | None
    ai_allocation_rationale: str | None
    created_date: datetime

    model_config = {"from_attributes": True}
