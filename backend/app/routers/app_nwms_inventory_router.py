import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_inventory_schema import InventoryCreate, InventoryUpdate, InventoryResponse
from app.services.app_nwms_inventory_service import InventoryService

router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.post("", response_model=InventoryResponse, status_code=status.HTTP_201_CREATED)
async def create_inventory(payload: InventoryCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new inventory record."""
    service = InventoryService(db)
    inventory = await service.create(payload, tenant_guid)
    return inventory


@router.get("", response_model=list[InventoryResponse])
async def list_inventory(
    db: DbDep,
    tenant_guid: TenantDep,
    product_guid: uuid.UUID | None = Query(default=None),
    location_guid: uuid.UUID | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists inventory records for the current tenant."""
    service = InventoryService(db)
    items, _ = await service.list_inventory(
        tenant_guid, product_guid=product_guid, location_guid=location_guid, skip=skip, limit=limit
    )
    return items


@router.get("/{inventory_guid}", response_model=InventoryResponse)
async def get_inventory(inventory_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single inventory record by GUID."""
    service = InventoryService(db)
    inventory = await service.get_by_guid(inventory_guid, tenant_guid)
    if inventory is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory record not found")
    return inventory


@router.patch("/{inventory_guid}", response_model=InventoryResponse)
async def update_inventory(inventory_guid: uuid.UUID, payload: InventoryUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates an inventory record's mutable fields."""
    service = InventoryService(db)
    inventory = await service.update(inventory_guid, tenant_guid, payload)
    if inventory is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory record not found")
    return inventory


@router.delete("/{inventory_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_inventory(inventory_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes an inventory record."""
    service = InventoryService(db)
    deleted = await service.delete(inventory_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory record not found")
