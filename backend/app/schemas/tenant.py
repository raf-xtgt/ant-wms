import uuid
from datetime import datetime
from pydantic import BaseModel, Field

class TenantBase(BaseModel):
    name: str = Field(..., min_length=3, max_length=100, description="Unique name of the tenant (company/warehouse group)")

class TenantCreate(TenantBase):
    pass

class TenantResponse(TenantBase):
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
