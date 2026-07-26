import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class PutawayTaskBase(BaseModel):
    warehouse_guid: uuid.UUID
    product_guid: uuid.UUID
    source: str = Field(..., pattern="^(inventory_upload|grn_item)$")
    quantity: int = Field(..., gt=0)


class PutawayTaskCreate(PutawayTaskBase):
    batch_guid: uuid.UUID | None = None
    source_guid: uuid.UUID | None = None
    suggested_location_guid: uuid.UUID | None = None
    confirmed_location_guid: uuid.UUID | None = None
    ai_confidence: float | None = Field(default=None, ge=0, le=100)
    ai_allocation_rationale: str | None = None
    assigned_user_guid: uuid.UUID | None = None


class PutawayTaskUpdate(BaseModel):
    status: str | None = Field(default=None, pattern="^(pending|allocated|stored|completed)$")
    suggested_location_guid: uuid.UUID | None = None
    confirmed_location_guid: uuid.UUID | None = None
    ai_confidence: float | None = Field(default=None, ge=0, le=100)
    ai_allocation_rationale: str | None = None
    assigned_user_guid: uuid.UUID | None = None


class PutawayTaskResponse(PutawayTaskBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    batch_guid: uuid.UUID | None
    source_guid: uuid.UUID | None
    suggested_location_guid: uuid.UUID | None
    confirmed_location_guid: uuid.UUID | None
    ai_confidence: float | None
    ai_allocation_rationale: str | None
    status: str
    assigned_user_guid: uuid.UUID | None
    created_date: datetime
    updated_date: datetime

    model_config = {"from_attributes": True}
