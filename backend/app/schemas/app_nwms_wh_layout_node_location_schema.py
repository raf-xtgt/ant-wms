import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class WhLayoutNodeLocationBase(BaseModel):
    location_code: str = Field(..., min_length=1, max_length=100, description="Row-Aisle-Shelf-Bin code")
    row_code: str = Field(..., min_length=1, max_length=50)
    aisle_code: str = Field(..., min_length=1, max_length=50)
    shelf_number: int = Field(..., ge=1)
    bin_number: int = Field(..., ge=1)


class WhLayoutNodeLocationCreate(WhLayoutNodeLocationBase):
    layout_node_guid: uuid.UUID
    qr_code_token: str = Field(..., min_length=1, max_length=255, description="Unique QR code token")


class WhLayoutNodeLocationUpdate(BaseModel):
    location_code: str | None = Field(default=None, min_length=1, max_length=100)
    status: str | None = Field(default=None, pattern="^(active|inactive)$")


class WhLayoutNodeLocationResponse(WhLayoutNodeLocationBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    layout_node_guid: uuid.UUID
    warehouse_guid: uuid.UUID
    floor_guid: uuid.UUID
    qr_code_token: str
    node_running_number: str | None = None
    running_number: str | None = None
    node_type: str
    display_label: str
    status: str
    created_date: datetime

    model_config = {"from_attributes": True}
