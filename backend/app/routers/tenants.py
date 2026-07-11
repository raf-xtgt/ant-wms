from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep
from app.schemas.tenant import TenantCreate, TenantResponse
from app.services.tenant_service import TenantService, DuplicateTenantError

router = APIRouter()

@router.post("", response_model=TenantResponse, status_code=status.HTTP_201_CREATED)
async def create_tenant(payload: TenantCreate, db: DbDep):
    """Creates a new tenant company/warehouse group."""
    service = TenantService(db)
    try:
        tenant = await service.create(payload)
        return tenant
    except DuplicateTenantError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

@router.get("", response_model=list[TenantResponse])
async def list_all_tenants(
    db: DbDep,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100)
):
    """Lists registered tenants for onboarding and administration."""
    service = TenantService(db)
    tenants, _ = await service.list_tenants(skip=skip, limit=limit)
    return tenants
