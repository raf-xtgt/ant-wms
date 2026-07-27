import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_grn_item_schema import (
    GrnItemCreate,
    GrnItemUpdate,
    GrnItemResponse,
    GrnItemListResponse,
)
from app.services.app_nwms_grn_item_service import (
    GrnItemService,
    MissingWarehouseError,
    GrnNotDraftError,
)

router = APIRouter(prefix="/grn-items", tags=["grn-items"])


@router.post("", response_model=GrnItemResponse, status_code=status.HTTP_201_CREATED)
async def create_grn_item(payload: GrnItemCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new GRN line item."""
    service = GrnItemService(db)
    try:
        item = await service.create(payload, tenant_guid)
    except (MissingWarehouseError, GrnNotDraftError) as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    return item


@router.get("", response_model=list[GrnItemListResponse])
async def list_grn_items(
    db: DbDep,
    tenant_guid: TenantDep,
    grn_guid: uuid.UUID | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists GRN items for the current tenant."""
    service = GrnItemService(db)
    items, _ = await service.list_items(tenant_guid, grn_guid=grn_guid, skip=skip, limit=limit)
    return items


@router.get("/{item_guid}", response_model=GrnItemResponse)
async def get_grn_item(item_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single GRN item by GUID."""
    service = GrnItemService(db)
    item = await service.get_by_guid(item_guid, tenant_guid)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GRN item not found")
    return item


@router.patch("/{item_guid}", response_model=GrnItemResponse)
async def update_grn_item(item_guid: uuid.UUID, payload: GrnItemUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates a GRN item's mutable fields."""
    service = GrnItemService(db)
    try:
        item = await service.update(item_guid, tenant_guid, payload)
    except (MissingWarehouseError, GrnNotDraftError) as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GRN item not found")
    return item


@router.delete("/{item_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_grn_item(item_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a GRN item."""
    service = GrnItemService(db)
    try:
        deleted = await service.delete(item_guid, tenant_guid)
    except (MissingWarehouseError, GrnNotDraftError) as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GRN item not found")
