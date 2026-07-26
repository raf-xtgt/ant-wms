import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class ProductBase(BaseModel):
    sku: str = Field(..., min_length=1, max_length=255)
    name: str = Field(..., min_length=1, max_length=255)


class ProductCreate(ProductBase):
    description: str | None = None
    unit_cost: float = Field(default=0.00, ge=0)
    category: str | None = Field(default=None, max_length=255)
    reorder_point: int = Field(default=10, ge=0)


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    unit_cost: float | None = Field(default=None, ge=0)
    category: str | None = None
    reorder_point: int | None = Field(default=None, ge=0)
    demand_classification: str | None = Field(
        default=None, pattern="^(stable-demand|trending-up|declining-demand)$"
    )
    demand_rationale: str | None = None


class ProductResponse(ProductBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    description: str | None
    unit_cost: float
    category: str | None
    reorder_point: int
    demand_classification: str
    demand_rationale: str | None
    last_analysis_date: datetime | None
    created_date: datetime
    quantity_on_hand: int = Field(default=0, description="Sum of on-hand quantity across all locations")
    quantity_unassigned: int = Field(
        default=0, description="On-hand quantity not yet assigned to a storage location"
    )

    model_config = {"from_attributes": True}
