import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class TenantBase(BaseModel):
    code: str = Field(..., min_length=2, max_length=100, description="Unique short code for the tenant")
    name: str = Field(..., min_length=3, max_length=255, description="Display name of the tenant")


class TenantCreate(TenantBase):
    domain_name: str | None = Field(default=None, max_length=255, description="Optional domain name")


class TenantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=3, max_length=255)
    domain_name: str | None = None
    status: str | None = Field(default=None, pattern="^(active|inactive|suspended)$")


class TenantResponse(TenantBase):
    guid: uuid.UUID
    domain_name: str | None
    status: str
    created_date: datetime

    model_config = {"from_attributes": True}
