import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class UserTenantLinkBase(BaseModel):
    role: str = Field(default="viewer", description="Role within the tenant (owner, manager, picker, viewer)")


class UserTenantLinkCreate(UserTenantLinkBase):
    user_guid: uuid.UUID
    tenant_guid: uuid.UUID


class UserTenantLinkResponse(UserTenantLinkBase):
    guid: uuid.UUID
    user_guid: uuid.UUID
    tenant_guid: uuid.UUID
    status: str
    created_date: datetime

    model_config = {"from_attributes": True}


class MembershipResponse(BaseModel):
    """Enriched membership info showing tenant details alongside the role."""

    tenant_guid: uuid.UUID
    tenant_code: str
    tenant_name: str
    role: str
    status: str

    model_config = {"from_attributes": True}
