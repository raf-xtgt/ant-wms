import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_inventory_batch_schema import (
    InventoryBatchCreate,
    InventoryBatchUpdate,
    InventoryBatchResponse,
)
from app.services.app_nwms_inventory_batch_service import InventoryBatchService, DuplicateBatchError

router = APIRouter(prefix="/inventory-batches", tags=["inventory-batches"])


@router.post("", response_model=InventoryBatchResponse, status_code=status.HTTP_201_CREATED)
async def create_batch(payload: InventoryBatchCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new inventory batch."""
    service = InventoryBatchService(db)
    try:
        batch = await service.create(payload, tenant_guid)
        return batch
    except DuplicateBatchError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("", response_model=list[InventoryBatchResponse])
async def list_batches(
    db: DbDep,
    tenant_guid: TenantDep,
    product_guid: uuid.UUID | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists inventory batches for the current tenant."""
    service = InventoryBatchService(db)
    batches, _ = await service.list_batches(tenant_guid, product_guid=product_guid, skip=skip, limit=limit)
    return batches


@router.get("/{batch_guid}", response_model=InventoryBatchResponse)
async def get_batch(batch_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single batch by GUID."""
    service = InventoryBatchService(db)
    batch = await service.get_by_guid(batch_guid, tenant_guid)
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Batch not found")
    return batch


@router.patch("/{batch_guid}", response_model=InventoryBatchResponse)
async def update_batch(batch_guid: uuid.UUID, payload: InventoryBatchUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates a batch's mutable fields."""
    service = InventoryBatchService(db)
    batch = await service.update(batch_guid, tenant_guid, payload)
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Batch not found")
    return batch


@router.delete("/{batch_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_batch(batch_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a batch."""
    service = InventoryBatchService(db)
    deleted = await service.delete(batch_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Batch not found")
