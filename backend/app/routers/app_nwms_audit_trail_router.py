from fastapi import APIRouter, HTTPException, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_audit_trail_schema import AuditTrailResponse
from app.services.app_nwms_audit_trail_service import AuditTrailService

router = APIRouter(prefix="/audit-trail", tags=["audit-trail"])


@router.get("/{sku}", response_model=AuditTrailResponse)
async def get_audit_trail(sku: str, db: DbDep, tenant_guid: TenantDep):
    """Assembles one SKU's end-to-end journey from Postgres, for the in-app lineage view."""
    service = AuditTrailService(db)
    result = await service.get_journey(sku, tenant_guid)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return result
