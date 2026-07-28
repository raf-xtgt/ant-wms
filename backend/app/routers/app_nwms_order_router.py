import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_order_schema import (
    OrderCreate,
    OrderUpdate,
    OrderResponse,
    GeneratePickingRouteRequest,
    OrderDiscrepancyReportResponse,
)
from app.schemas.app_nwms_picking_route_schema import PickingRouteResponse
from app.services.app_nwms_order_service import (
    OrderService,
    DuplicateOrderError,
    OrderNotPendingError,
    AgenticGenerationUnavailableError,
    UnresolvableLocationError,
    RouteNotCompletedError,
    OrderNotPackedError,
)

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def create_order(payload: OrderCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new outbound order."""
    service = OrderService(db)
    try:
        order = await service.create(payload, tenant_guid)
        return order
    except DuplicateOrderError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("", response_model=list[OrderResponse])
async def list_orders(
    db: DbDep,
    tenant_guid: TenantDep,
    status_filter: str | None = Query(default=None, alias="status"),
    channel: str | None = Query(default=None),
    search: str | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists orders for the current tenant."""
    service = OrderService(db)
    orders, _ = await service.list_orders(
        tenant_guid,
        status=status_filter,
        channel=channel,
        search=search,
        skip=skip,
        limit=limit,
    )
    return orders


@router.get("/channels", response_model=list[str])
async def list_order_channels(db: DbDep, tenant_guid: TenantDep):
    """Distinct channels in use, for the orders list Channel filter."""
    service = OrderService(db)
    return await service.list_channels(tenant_guid)


@router.get("/{order_guid}", response_model=OrderResponse)
async def get_order(order_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single order by GUID."""
    service = OrderService(db)
    order = await service.get_by_guid(order_guid, tenant_guid)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return order


@router.patch("/{order_guid}", response_model=OrderResponse)
async def update_order(order_guid: uuid.UUID, payload: OrderUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates an order's mutable fields."""
    service = OrderService(db)
    order = await service.update(order_guid, tenant_guid, payload)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return order


@router.delete("/{order_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_order(order_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes an order."""
    service = OrderService(db)
    deleted = await service.delete(order_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")


@router.post(
    "/{order_guid}/generate-picking-route",
    response_model=PickingRouteResponse,
    status_code=status.HTTP_201_CREATED,
)
async def generate_picking_route(
    order_guid: uuid.UUID,
    db: DbDep,
    tenant_guid: TenantDep,
    payload: GeneratePickingRouteRequest | None = None,
):
    """Generates a pending order's picking route and its ordered steps."""
    service = OrderService(db)
    try:
        route = await service.generate_picking_route(
            order_guid,
            tenant_guid,
            generation_method=payload.generation_method if payload else "deterministic",
        )
    except AgenticGenerationUnavailableError as e:
        raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=str(e))
    except (OrderNotPendingError, UnresolvableLocationError) as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    if route is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return route


@router.get("/{order_guid}/discrepancy-report", response_model=OrderDiscrepancyReportResponse)
async def get_discrepancy_report(order_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Reports requested-vs-picked per line for an order."""
    service = OrderService(db)
    report = await service.get_discrepancy_report(order_guid, tenant_guid)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return report


@router.post("/{order_guid}/confirm-packing", response_model=OrderResponse)
async def confirm_packing(order_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Moves a fully picked order to Packed."""
    service = OrderService(db)
    try:
        order = await service.confirm_packing(order_guid, tenant_guid)
    except RouteNotCompletedError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return order


@router.post("/{order_guid}/mark-shipped", response_model=OrderResponse)
async def mark_shipped(order_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Moves a packed order to Shipped."""
    service = OrderService(db)
    try:
        order = await service.mark_shipped(order_guid, tenant_guid)
    except OrderNotPackedError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return order
