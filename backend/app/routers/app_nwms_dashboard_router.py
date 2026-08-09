from fastapi import APIRouter

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_dashboard_schema import DashboardSummaryResponse
from app.services.app_nwms_dashboard_service import DashboardService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummaryResponse)
async def get_dashboard_summary(db: DbDep, tenant_guid: TenantDep):
    """Aggregates the landing page's four tiles in one round trip.

    No 404 branch: a tenant that has done nothing yet is a valid all-zeros
    summary, not a missing resource.
    """
    service = DashboardService(db)
    return await service.get_summary(tenant_guid)
