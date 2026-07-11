import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_warehouse_schema import WarehouseCreate, WarehouseUpdate, WarehouseResponse
from app.services.app_nwms_warehouse_service import WarehouseService, DuplicateWarehouseError

router = APIRouter(prefix="/warehouses", tags=["warehouses"])


@router.post("", response_model=WarehouseResponse, status_code=status.HTTP_201_CREATED)
async def create_warehouse(payload: WarehouseCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new warehouse for the current tenant."""
    service = WarehouseService(db)
    try:
        warehouse = await service.create(payload, tenant_guid)
        return warehouse
    except DuplicateWarehouseError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("", response_model=list[WarehouseResponse])
async def list_warehouses(
    db: DbDep,
    tenant_guid: TenantDep,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists all warehouses for the current tenant."""
    service = WarehouseService(db)
    warehouses, _ = await service.list_warehouses(tenant_guid, skip=skip, limit=limit)
    return warehouses


@router.get("/{warehouse_guid}", response_model=WarehouseResponse)
async def get_warehouse(warehouse_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single warehouse by GUID."""
    service = WarehouseService(db)
    warehouse = await service.get_by_guid(warehouse_guid, tenant_guid)
    if warehouse is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found")
    return warehouse


@router.patch("/{warehouse_guid}", response_model=WarehouseResponse)
async def update_warehouse(warehouse_guid: uuid.UUID, payload: WarehouseUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates a warehouse's mutable fields."""
    service = WarehouseService(db)
    warehouse = await service.update(warehouse_guid, tenant_guid, payload)
    if warehouse is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found")
    return warehouse


@router.delete("/{warehouse_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_warehouse(warehouse_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a warehouse."""
    service = WarehouseService(db)
    deleted = await service.delete(warehouse_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found")
