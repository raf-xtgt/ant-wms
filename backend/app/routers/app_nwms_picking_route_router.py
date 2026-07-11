import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_picking_route_schema import (
    PickingRouteCreate,
    PickingRouteUpdate,
    PickingRouteResponse,
)
from app.services.app_nwms_picking_route_service import PickingRouteService

router = APIRouter(prefix="/picking-routes", tags=["picking-routes"])


@router.post("", response_model=PickingRouteResponse, status_code=status.HTTP_201_CREATED)
async def create_picking_route(payload: PickingRouteCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new picking route for an order."""
    service = PickingRouteService(db)
    route = await service.create(payload, tenant_guid)
    return route


@router.get("", response_model=list[PickingRouteResponse])
async def list_picking_routes(
    db: DbDep,
    tenant_guid: TenantDep,
    order_guid: uuid.UUID | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists picking routes for the current tenant."""
    service = PickingRouteService(db)
    routes, _ = await service.list_routes(tenant_guid, order_guid=order_guid, skip=skip, limit=limit)
    return routes


@router.get("/{route_guid}", response_model=PickingRouteResponse)
async def get_picking_route(route_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single picking route by GUID."""
    service = PickingRouteService(db)
    route = await service.get_by_guid(route_guid, tenant_guid)
    if route is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Picking route not found")
    return route


@router.patch("/{route_guid}", response_model=PickingRouteResponse)
async def update_picking_route(route_guid: uuid.UUID, payload: PickingRouteUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates a picking route's mutable fields."""
    service = PickingRouteService(db)
    route = await service.update(route_guid, tenant_guid, payload)
    if route is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Picking route not found")
    return route


@router.delete("/{route_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_picking_route(route_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a picking route."""
    service = PickingRouteService(db)
    deleted = await service.delete(route_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Picking route not found")
