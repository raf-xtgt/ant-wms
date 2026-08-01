"""Router for AI agent endpoints.

Mounted under /api/nwms with prefix "/agents". Contains on-demand trigger
endpoints for agents that aren't triggered by standard CRUD actions.

Currently: POST /agents/market-trend-analyst/run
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
