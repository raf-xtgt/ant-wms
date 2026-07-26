import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_wh_layout_node_location_schema import (
    WhLayoutNodeLocationCreate,
    WhLayoutNodeLocationUpdate,
    WhLayoutNodeLocationResponse,
)
from app.services.app_nwms_wh_layout_node_location_service import (
    WhLayoutNodeLocationService,
    DuplicateLocationError,
)

router = APIRouter(prefix="/wh-layout-node-locations", tags=["warehouse-layout-node-locations"])


@router.post("", response_model=WhLayoutNodeLocationResponse, status_code=status.HTTP_201_CREATED)
async def create_location(payload: WhLayoutNodeLocationCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new storage location within a layout node."""
    service = WhLayoutNodeLocationService(db)
    try:
        location = await service.create(payload, tenant_guid)
        return location
    except DuplicateLocationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("", response_model=list[WhLayoutNodeLocationResponse])
async def list_locations(
    db: DbDep,
    tenant_guid: TenantDep,
    layout_node_guid: uuid.UUID | None = Query(default=None, description="Filter by layout node"),
    warehouse_guid: uuid.UUID | None = Query(default=None, description="Filter by warehouse"),
    floor_guid: uuid.UUID | None = Query(default=None, description="Filter by floor"),
    search: str | None = Query(default=None, description="Case-insensitive match on location code"),
    status_filter: str | None = Query(
        default=None, alias="status", description="Filter by location status"
    ),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists storage locations for the current tenant."""
    service = WhLayoutNodeLocationService(db)
    locations, _ = await service.list_locations(
        tenant_guid,
        layout_node_guid=layout_node_guid,
        warehouse_guid=warehouse_guid,
        floor_guid=floor_guid,
        search=search,
        status=status_filter,
        skip=skip,
        limit=limit,
    )
    return locations


@router.get("/{location_guid}", response_model=WhLayoutNodeLocationResponse)
async def get_location(location_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single storage location by GUID."""
    service = WhLayoutNodeLocationService(db)
    location = await service.get_by_guid(location_guid, tenant_guid)
    if location is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found")
    return location


@router.patch("/{location_guid}", response_model=WhLayoutNodeLocationResponse)
async def update_location(
    location_guid: uuid.UUID, payload: WhLayoutNodeLocationUpdate, db: DbDep, tenant_guid: TenantDep
):
    """Updates a storage location's mutable fields."""
    service = WhLayoutNodeLocationService(db)
    location = await service.update(location_guid, tenant_guid, payload)
    if location is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found")
    return location


@router.delete("/{location_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_location(location_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a storage location."""
    service = WhLayoutNodeLocationService(db)
    deleted = await service.delete(location_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found")
