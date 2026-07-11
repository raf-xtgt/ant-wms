import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class ShuffleTaskBase(BaseModel):
    warehouse_guid: uuid.UUID
    product_guid: uuid.UUID
    from_location_guid: uuid.UUID
    to_location_guid: uuid.UUID
    quantity: int = Field(..., gt=0)


class ShuffleTaskCreate(ShuffleTaskBase):
    batch_guid: uuid.UUID | None = None
    reason: str | None = None
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    assigned_user_guid: uuid.UUID | None = None


class ShuffleTaskUpdate(BaseModel):
    status: str | None = Field(default=None, pattern="^(pending|in-progress|completed|cancelled)$")
    priority: str | None = Field(default=None, pattern="^(low|medium|high|critical)$")
    assigned_user_guid: uuid.UUID | None = None
    reason: str | None = None


class ShuffleTaskResponse(ShuffleTaskBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    batch_guid: uuid.UUID | None
    reason: str | None
    priority: str
    status: str
    assigned_user_guid: uuid.UUID | None
    created_date: datetime
    updated_date: datetime

    model_config = {"from_attributes": True}
