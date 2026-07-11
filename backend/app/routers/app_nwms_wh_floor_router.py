import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_wh_floor_schema import WhFloorCreate, WhFloorUpdate, WhFloorResponse
from app.services.app_nwms_wh_floor_service import WhFloorService, DuplicateFloorError

router = APIRouter(prefix="/wh-floors", tags=["warehouse-floors"])


@router.post("", response_model=WhFloorResponse, status_code=status.HTTP_201_CREATED)
async def create_floor(payload: WhFloorCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new floor for a warehouse."""
    service = WhFloorService(db)
    try:
        floor = await service.create(payload, tenant_guid)
        return floor
    except DuplicateFloorError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("", response_model=list[WhFloorResponse])
async def list_floors(
    db: DbDep,
    tenant_guid: TenantDep,
    wh_guid: uuid.UUID | None = Query(default=None, description="Filter by warehouse"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists all floors for the current tenant, optionally filtered by warehouse."""
    service = WhFloorService(db)
    floors, _ = await service.list_floors(tenant_guid, wh_guid=wh_guid, skip=skip, limit=limit)
    return floors


@router.get("/{floor_guid}", response_model=WhFloorResponse)
async def get_floor(floor_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single floor by GUID."""
    service = WhFloorService(db)
    floor = await service.get_by_guid(floor_guid, tenant_guid)
    if floor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Floor not found")
    return floor


@router.patch("/{floor_guid}", response_model=WhFloorResponse)
async def update_floor(floor_guid: uuid.UUID, payload: WhFloorUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates a floor's mutable fields."""
    service = WhFloorService(db)
    floor = await service.update(floor_guid, tenant_guid, payload)
    if floor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Floor not found")
    return floor


@router.delete("/{floor_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_floor(floor_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a floor."""
    service = WhFloorService(db)
    deleted = await service.delete(floor_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Floor not found")
