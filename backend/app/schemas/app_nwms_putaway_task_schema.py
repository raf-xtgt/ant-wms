import uuid
from datetime import datetime
from pydantic import BaseModel, Field


class PutawayTaskBase(BaseModel):
    warehouse_guid: uuid.UUID
    product_guid: uuid.UUID
    source: str = Field(..., pattern="^(inventory_upload|grn_item)$")
    quantity: int = Field(..., gt=0)


class PutawayTaskCreate(PutawayTaskBase):
    batch_guid: uuid.UUID | None = None
    inventory_guid: uuid.UUID | None = None
    source_guid: uuid.UUID | None = None
    suggested_location_guid: uuid.UUID | None = None
    confirmed_location_guid: uuid.UUID | None = None
    ai_confidence: float | None = Field(default=None, ge=0, le=100)
    ai_allocation_rationale: str | None = None
    assigned_user_guid: uuid.UUID | None = None


class PutawayTaskUpdate(BaseModel):
    status: str | None = Field(default=None, pattern="^(pending|allocated|stored|completed)$")
    suggested_location_guid: uuid.UUID | None = None
    confirmed_location_guid: uuid.UUID | None = None
    ai_confidence: float | None = Field(default=None, ge=0, le=100)
    ai_allocation_rationale: str | None = None
    assigned_user_guid: uuid.UUID | None = None


class ConfirmPlacementRequest(BaseModel):
    """Optional body for confirm-placement.

    `location_guid` overrides the task's suggested location when the stock
    physically ended up somewhere else. Omitted (or null) means confirm the
    suggested location as-is.
    """

    location_guid: uuid.UUID | None = None


class PutawayTaskResponse(PutawayTaskBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    batch_guid: uuid.UUID | None
    inventory_guid: uuid.UUID | None
    source_guid: uuid.UUID | None
    source_label: str | None = None
    suggested_location_guid: uuid.UUID | None
    confirmed_location_guid: uuid.UUID | None
    ai_confidence: float | None
    ai_allocation_rationale: str | None
    status: str
    assigned_user_guid: uuid.UUID | None
    created_date: datetime
    updated_date: datetime

    model_config = {"from_attributes": True}


class PutawayTaskBoardItem(PutawayTaskResponse):
    """A task pre-joined with the display fields the putaway board needs.

    Saves the board from a per-row product/location lookup round trip.
    """

    product_sku: str
    product_name: str
    suggested_location_code: str | None = None
    confirmed_location_code: str | None = None


class PutawayStatusCounts(BaseModel):
    total: int
    unallocated: int
    pending_placement: int
    placed: int


class PutawayTaskBoardResponse(BaseModel):
    items: list[PutawayTaskBoardItem]
    total: int
    counts: PutawayStatusCounts


# ---------------------------------------------------------------------------
# Putaway Planner Agent — suggest-location response
# ---------------------------------------------------------------------------


class DataHubPutawayPublishSummary(BaseModel):
    """What the suggest-location endpoint managed to write to DataHub."""

    status: str
    document_urn: str | None = None
    error: str | None = None


class SuggestLocationResponse(BaseModel):
    """The Putaway Planner Agent's suggestion, returned from POST /suggest-location."""

    guid: uuid.UUID
    suggested_location_guid: uuid.UUID
    suggested_location_code: str | None = None
    ai_confidence: float
    ai_allocation_rationale: str
    pick_path_cost: float
    demand_tag: str | None = None
    consolidation: bool = False
    candidates_evaluated: int = 0
    datahub: DataHubPutawayPublishSummary | None = None


class SuggestPendingLocationsResponse(BaseModel):
    """Result of running the Putaway Planner Agent over every pending, unsuggested task.

    `processed` counts the tasks this call actually attempted — bounded by the
    server-side cap, not the tenant's total pending backlog. A task that raised
    lands in `failed` rather than failing the whole request, so this response is
    always a 200.
    """

    processed: int
    suggested: list[SuggestLocationResponse]
    failed: list[dict]  # [{"task_guid": ..., "error": ...}]
