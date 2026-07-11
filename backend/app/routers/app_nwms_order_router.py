import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_order_schema import OrderCreate, OrderUpdate, OrderResponse
from app.services.app_nwms_order_service import OrderService, DuplicateOrderError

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
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists orders for the current tenant."""
    service = OrderService(db)
    orders, _ = await service.list_orders(tenant_guid, status=status_filter, skip=skip, limit=limit)
    return orders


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
