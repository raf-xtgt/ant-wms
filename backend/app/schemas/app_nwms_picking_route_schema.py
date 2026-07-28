import uuid
from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class PickingRouteBase(BaseModel):
    order_guid: uuid.UUID


class PickingRouteCreate(PickingRouteBase):
    assigned_user_guid: uuid.UUID | None = None
    generation_method: str = Field(default="deterministic", pattern="^(deterministic|agentic)$")
    optimized_path_json: dict[str, Any] | None = None


class PickingRouteUpdate(BaseModel):
    assigned_user_guid: uuid.UUID | None = None
    status: str | None = Field(default=None, pattern="^(generated|in-progress|completed|cancelled)$")
    generation_method: str | None = Field(default=None, pattern="^(deterministic|agentic)$")
    optimized_path_json: dict[str, Any] | None = None


class PickingRouteResponse(PickingRouteBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    assigned_user_guid: uuid.UUID | None
    status: str
    generation_method: str
    optimized_path_json: dict[str, Any] | None
    created_date: datetime

    model_config = {"from_attributes": True}
