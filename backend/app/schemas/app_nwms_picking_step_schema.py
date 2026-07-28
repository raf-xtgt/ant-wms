import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class PickingStepBase(BaseModel):
    route_guid: uuid.UUID
    step_sequence: int = Field(..., ge=1)
    product_guid: uuid.UUID
    location_guid: uuid.UUID
    quantity_to_pick: int = Field(..., gt=0)


class PickingStepCreate(PickingStepBase):
    pass


class PickingStepUpdate(BaseModel):
    quantity_actually_picked: int | None = Field(default=None, ge=0)
    status: str | None = Field(default=None, pattern="^(pending|in-progress|completed|skipped)$")


class PickingStepMarkPickedRequest(BaseModel):
    quantity_actually_picked: int = Field(..., ge=0)


class PickingStepResponse(PickingStepBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    quantity_actually_picked: int
    status: str
    created_date: datetime

    model_config = {"from_attributes": True}


class PickingStepMarkPickedResponse(PickingStepResponse):
    # Resolved by the service rather than mapped on the model — tells the frontend
    # whether this pick closed the route and the Discrepancy Report should open.
    route_completed: bool = False
