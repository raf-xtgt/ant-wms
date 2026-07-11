import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class WhFloorBase(BaseModel):
    floor_code: str = Field(..., min_length=1, max_length=100, description="Floor identifier code")


class WhFloorCreate(WhFloorBase):
    wh_guid: uuid.UUID = Field(..., description="Parent warehouse GUID")
    grid_width: int = Field(default=60, ge=1, description="Grid width in units")
    grid_height: int = Field(default=40, ge=1, description="Grid height in units")


class WhFloorUpdate(BaseModel):
    floor_code: str | None = Field(default=None, min_length=1, max_length=100)
    grid_width: int | None = Field(default=None, ge=1)
    grid_height: int | None = Field(default=None, ge=1)
    status: str | None = Field(default=None, pattern="^(active|inactive)$")


class WhFloorResponse(WhFloorBase):
    guid: uuid.UUID
    wh_guid: uuid.UUID
    tenant_guid: uuid.UUID
    status: str
    grid_width: int
    grid_height: int
    created_date: datetime

    model_config = {"from_attributes": True}
