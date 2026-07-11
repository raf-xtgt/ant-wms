import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep
from app.schemas.tenant import TenantCreate, TenantUpdate, TenantResponse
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
            detail=str(e),
        )


@router.get("", response_model=list[TenantResponse])
async def list_all_tenants(
    db: DbDep,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    status_filter: str | None = Query(None, alias="status"),
):
    """Lists registered tenants with optional status filtering."""
    service = TenantService(db)
    tenants, _ = await service.list_tenants(skip=skip, limit=limit, status=status_filter)
    return tenants


@router.get("/{tenant_guid}", response_model=TenantResponse)
async def get_tenant(tenant_guid: uuid.UUID, db: DbDep):
    """Retrieves a single tenant by GUID."""
    service = TenantService(db)
    tenant = await service.get_by_guid(tenant_guid)
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant not found",
        )
    return tenant


@router.patch("/{tenant_guid}", response_model=TenantResponse)
async def update_tenant(tenant_guid: uuid.UUID, payload: TenantUpdate, db: DbDep):
    """Updates a tenant's mutable fields (name, domain_name, status)."""
    service = TenantService(db)
    tenant = await service.update(tenant_guid, payload)
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant not found",
        )
    return tenant
