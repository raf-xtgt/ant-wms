import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class WarehouseBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, description="Warehouse name")


class WarehouseCreate(WarehouseBase):
    address: str | None = Field(default=None, description="Physical address")


class WarehouseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    address: str | None = None
    status: str | None = Field(default=None, pattern="^(active|inactive)$")


class WarehouseResponse(WarehouseBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    address: str | None
    status: str
    created_date: datetime

    model_config = {"from_attributes": True}
