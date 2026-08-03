import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class EntityHdrBase(BaseModel):
    entity_type: str = Field(
        ..., pattern="^(SUPPLIER|BUYER)$", description="SUPPLIER or BUYER"
    )
    name: str = Field(..., min_length=1, max_length=255, description="Entity name")


class EntityHdrCreate(EntityHdrBase):
    address: str | None = Field(default=None, description="Physical address")
    phone: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=255)


class EntityHdrUpdate(BaseModel):
    entity_type: str | None = Field(default=None, pattern="^(SUPPLIER|BUYER)$")
    name: str | None = Field(default=None, min_length=1, max_length=255)
    address: str | None = None
    phone: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=255)
    status: str | None = Field(default=None, pattern="^(active|inactive)$")


class EntityHdrResponse(EntityHdrBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    address: str | None
    phone: str | None
    email: str | None
    status: str
    created_date: datetime

    model_config = {"from_attributes": True}
