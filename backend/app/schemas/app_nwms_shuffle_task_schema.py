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


class ShuffleTaskBoardItem(ShuffleTaskResponse):
    """A task pre-joined with the display fields the reslot board needs.

    Both location codes are non-optional: unlike a putaway task's suggested /
    confirmed locations, a shuffle task's from/to are NOT NULL by the time the
    row exists, so these are inner joins that can't come back empty.
    """

    product_sku: str
    product_name: str
    from_location_code: str
    to_location_code: str


class ShuffleStatusCounts(BaseModel):
    total: int
    open: int  # pending + in-progress — still actionable
    completed: int
    cancelled: int


class ShuffleTaskBoardResponse(BaseModel):
    items: list[ShuffleTaskBoardItem]
    total: int
    counts: ShuffleStatusCounts
