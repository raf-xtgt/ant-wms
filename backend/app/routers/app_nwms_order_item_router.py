import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_order_item_schema import OrderItemCreate, OrderItemUpdate, OrderItemResponse
from app.services.app_nwms_order_item_service import OrderItemService

router = APIRouter(prefix="/order-items", tags=["order-items"])


@router.post("", response_model=OrderItemResponse, status_code=status.HTTP_201_CREATED)
async def create_order_item(payload: OrderItemCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new order line item."""
    service = OrderItemService(db)
    item = await service.create(payload, tenant_guid)
    return item


@router.get("", response_model=list[OrderItemResponse])
async def list_order_items(
    db: DbDep,
    tenant_guid: TenantDep,
    order_guid: uuid.UUID | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists order items for the current tenant."""
    service = OrderItemService(db)
    items, _ = await service.list_items(tenant_guid, order_guid=order_guid, skip=skip, limit=limit)
    return items


@router.get("/{item_guid}", response_model=OrderItemResponse)
async def get_order_item(item_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single order item by GUID."""
    service = OrderItemService(db)
    item = await service.get_by_guid(item_guid, tenant_guid)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order item not found")
    return item


@router.patch("/{item_guid}", response_model=OrderItemResponse)
async def update_order_item(item_guid: uuid.UUID, payload: OrderItemUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates an order item's mutable fields."""
    service = OrderItemService(db)
    item = await service.update(item_guid, tenant_guid, payload)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order item not found")
    return item


@router.delete("/{item_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_order_item(item_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes an order item."""
    service = OrderItemService(db)
    deleted = await service.delete(item_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order item not found")
