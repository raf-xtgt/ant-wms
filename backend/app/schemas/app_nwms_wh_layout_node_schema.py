import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class WhLayoutNodeBase(BaseModel):
    category: str = Field(..., max_length=50, description="'storage' or 'zone'")
    type: str = Field(..., max_length=50, description="e.g. 'rack', 'shelf', 'receiving'")
    name: str = Field(..., min_length=1, max_length=255)
    x: int = Field(..., ge=0)
    y: int = Field(..., ge=0)
    w: int = Field(..., ge=1)
    h: int = Field(..., ge=1)


class WhLayoutNodeCreate(WhLayoutNodeBase):
    warehouse_guid: uuid.UUID
    floor_guid: uuid.UUID
    row_code: str | None = Field(default=None, max_length=50)
    aisle_code: str | None = Field(default=None, max_length=50)
    shelves_count: int | None = Field(default=None, ge=0)
    bins_per_shelf: int | None = Field(default=None, ge=0)


class WhLayoutNodeUpdate(BaseModel):
    category: str | None = Field(default=None, max_length=50)
    type: str | None = Field(default=None, max_length=50)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    x: int | None = Field(default=None, ge=0)
    y: int | None = Field(default=None, ge=0)
    w: int | None = Field(default=None, ge=1)
    h: int | None = Field(default=None, ge=1)
    row_code: str | None = None
    aisle_code: str | None = None
    shelves_count: int | None = None
    bins_per_shelf: int | None = None


class WhLayoutNodeResponse(WhLayoutNodeBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    warehouse_guid: uuid.UUID
    floor_guid: uuid.UUID
    running_number: str | None = None
    row_code: str | None
    aisle_code: str | None
    shelves_count: int | None
    bins_per_shelf: int | None
    created_date: datetime
    updated_date: datetime

    model_config = {"from_attributes": True}


class WhLayoutNodeSyncItem(WhLayoutNodeBase):
    row_code: str | None = Field(default=None, max_length=50)
    aisle_code: str | None = Field(default=None, max_length=50)
    shelves_count: int | None = Field(default=None, ge=0)
    bins_per_shelf: int | None = Field(default=None, ge=0)


class WhLayoutNodeSync(BaseModel):
    floor_guid: uuid.UUID
    warehouse_guid: uuid.UUID
    nodes: list[WhLayoutNodeSyncItem]

