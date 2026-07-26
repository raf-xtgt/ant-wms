import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class GrnBase(BaseModel):
    grn_number: str = Field(..., min_length=1, max_length=100)


class GrnCreate(GrnBase):
    uploaded_by: uuid.UUID | None = None
    warehouse_guid: uuid.UUID


class GrnUpdate(BaseModel):
    status: str | None = Field(default=None, pattern="^(uploaded|processing|completed|cancelled)$")


class GrnResponse(GrnBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    uploaded_by: uuid.UUID | None
    warehouse_guid: uuid.UUID | None
    status: str
    created_date: datetime

    model_config = {"from_attributes": True}
