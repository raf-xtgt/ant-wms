"""Router for AI agent endpoints.

Mounted under /api/nwms with prefix "/agents". Contains on-demand trigger
endpoints for agents that aren't triggered by standard CRUD actions.

Currently:
- POST /agents/market-trend-analyst/run
- POST /agents/warehouse-optimization/run
"""

import uuid
from typing import Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.dependencies import DbDep, TenantDep

router = APIRouter(prefix="/agents", tags=["agents"])


# ---------------------------------------------------------------------------
# Response schema
# ---------------------------------------------------------------------------


class TrustGateResponse(BaseModel):
    trusted: bool
    failing_assertions: list[dict] = Field(default_factory=list)
    datasets_checked: list[str] = Field(default_factory=list)


class DataHubDeclineResponse(BaseModel):
    status: str
    document_urn: Optional[str] = None
    error: Optional[str] = None


class SkuChangeResponse(BaseModel):
    sku: str
    previous_classification: Optional[str] = None
    new_classification: str
    rationale: str
    datahub_tag: str
    datahub_doc: str


class MarketTrendCycleResponse(BaseModel):
    """Full response from POST /agents/market-trend-analyst/run."""

    status: str  # "classified" | "declined"
    eligible_count: int = 0
    classified_count: int = 0
    skipped_count: int = 0
    trust_gate: Optional[TrustGateResponse] = None
    changes: list[SkuChangeResponse] = Field(default_factory=list)
    datahub_decline: Optional[DataHubDeclineResponse] = None
    errors: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


@router.post(
    "/market-trend-analyst/run",
    response_model=MarketTrendCycleResponse,
)
async def run_market_trend_analyst(
    db: DbDep,
    tenant_guid: TenantDep,
    limit: Optional[int] = Query(
        default=None,
        description="Override MAX_PRODUCTS_PER_CYCLE for testing",
        ge=1,
        le=500,
    ),
):
    """Run the Market Trend Analyst agent for the authenticated tenant.

    On-demand trigger — no scheduler, no cron. Returns the trust-gate verdict,
    counts (eligible/classified/skipped), and the list of SKU classification
    changes so a human can see exactly what changed.
    """
    from app.agents.market_trend_analyst import run_cycle

    result = await run_cycle(
        db=db,
        tenant_guid=tenant_guid,
        limit=limit,
    )

    # Map the dataclass to the response model
    trust_gate = None
    if result.trust_gate:
        trust_gate = TrustGateResponse(**result.trust_gate)

    datahub_decline = None
    if result.datahub_decline:
        datahub_decline = DataHubDeclineResponse(**result.datahub_decline)

    changes = [SkuChangeResponse(**c) for c in result.changes]

    return MarketTrendCycleResponse(
        status=result.status,
        eligible_count=result.eligible_count,
        classified_count=result.classified_count,
        skipped_count=result.skipped_count,
        trust_gate=trust_gate,
        changes=changes,
        datahub_decline=datahub_decline,
        errors=result.errors,
    )


# ---------------------------------------------------------------------------
# Warehouse Optimization Agent
# ---------------------------------------------------------------------------


class OptimizationTaskResponse(BaseModel):
    task_guid: str
    sku: str
    from_location: str
    to_location: str
    quantity: int
    priority: str
    reason: str
    datahub_tag: str
    datahub_doc: str
    datahub_process: str


class StaleSkippedSkuResponse(BaseModel):
    """Why one SKU was skipped by the staleness gate.

    `stale_skipped_count` says how many; this says which, and on what evidence.
    Both timestamps are null when the skip was for a missing lineage edge rather
    than an assertion failure — there was nothing to compare.
    """

    sku: str
    reason: Optional[str] = None
    lineage_timestamp_ms: Optional[int] = None
    assertion_failure_after_ms: Optional[int] = None


class WarehouseOptimizationCycleResponse(BaseModel):
    """Full response from POST /agents/warehouse-optimization/run."""

    status: str  # "optimized" | "no_candidates"
    eligible_count: int = 0
    stale_skipped_count: int = 0
    already_tagged_count: int = 0
    well_placed_count: int = 0
    tasks_created: int = 0
    tasks: list[OptimizationTaskResponse] = Field(default_factory=list)
    stale_skipped: list[StaleSkippedSkuResponse] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


@router.post(
    "/warehouse-optimization/run",
    response_model=WarehouseOptimizationCycleResponse,
)
async def run_warehouse_optimization(
    db: DbDep,
    tenant_guid: TenantDep,
    limit: Optional[int] = Query(
        default=None,
        description="Override MAX_PRODUCTS_PER_CYCLE for testing",
        ge=1,
        le=500,
    ),
):
    """Run the Warehouse Optimization agent for the authenticated tenant.

    On-demand trigger. Evaluates demand-tagged products for mis-slotting,
    generates shuffle tasks for stock that should be relocated, and writes
    reslot-candidate tags + rationale documents to DataHub.
    """
    from app.agents.warehouse_optimization import run_cycle

    result = await run_cycle(
        db=db,
        tenant_guid=tenant_guid,
        limit=limit,
    )

    tasks = [OptimizationTaskResponse(**t) for t in result.tasks]
    stale_skipped = [StaleSkippedSkuResponse(**s) for s in result.stale_skipped]

    return WarehouseOptimizationCycleResponse(
        status=result.status,
        eligible_count=result.eligible_count,
        stale_skipped_count=result.stale_skipped_count,
        already_tagged_count=result.already_tagged_count,
        well_placed_count=result.well_placed_count,
        tasks_created=result.tasks_created,
        tasks=tasks,
        stale_skipped=stale_skipped,
        errors=result.errors,
    )
