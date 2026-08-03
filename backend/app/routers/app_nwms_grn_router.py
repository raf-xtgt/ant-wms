import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_grn_schema import GrnCreate, GrnUpdate, GrnResponse
from app.services.app_nwms_grn_service import (
    GrnService,
    DuplicateGrnError,
    GrnAlreadyFinalizedError,
    GrnFinalizedError,
    GrnPurchaseOrderMissingError,
    GrnWarehouseLockedError,
)

router = APIRouter(prefix="/grns", tags=["goods-received-notes"])


@router.post("", response_model=GrnResponse, status_code=status.HTTP_201_CREATED)
async def create_grn(payload: GrnCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new Goods Received Note."""
    service = GrnService(db)
    try:
        grn = await service.create(payload, tenant_guid)
        return grn
    except DuplicateGrnError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("", response_model=list[GrnResponse])
async def list_grns(
    db: DbDep,
    tenant_guid: TenantDep,
    status_filter: str | None = Query(default=None, alias="status"),
    doc_status: str | None = Query(default=None, pattern="^(DRAFT|FINAL)$"),
    warehouse_guid: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, description="Case-insensitive match on GRN number"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists GRNs for the current tenant."""
    service = GrnService(db)
    grns, _ = await service.list_grns(
        tenant_guid,
        status=status_filter,
        doc_status=doc_status,
        warehouse_guid=warehouse_guid,
        search=search,
        skip=skip,
        limit=limit,
    )
    return grns


@router.get("/{grn_guid}", response_model=GrnResponse)
async def get_grn(grn_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single GRN by GUID."""
    service = GrnService(db)
    grn = await service.get_by_guid(grn_guid, tenant_guid)
    if grn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GRN not found")
    return grn


@router.post("/{grn_guid}/finalize", response_model=GrnResponse)
async def finalize_grn(grn_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Finalizes a Draft GRN, generating its inventory and putaway tasks."""
    service = GrnService(db)
    try:
        grn = await service.finalize(grn_guid, tenant_guid)
    except (GrnAlreadyFinalizedError, GrnPurchaseOrderMissingError) as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    if grn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GRN not found")
    return grn


@router.patch("/{grn_guid}", response_model=GrnResponse)
async def update_grn(grn_guid: uuid.UUID, payload: GrnUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates a GRN's status."""
    service = GrnService(db)
    try:
        grn = await service.update(grn_guid, tenant_guid, payload)
    except (GrnFinalizedError, GrnWarehouseLockedError) as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    if grn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GRN not found")
    return grn


@router.delete("/{grn_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_grn(grn_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a GRN."""
    service = GrnService(db)
    try:
        deleted = await service.delete(grn_guid, tenant_guid)
    except GrnFinalizedError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GRN not found")
