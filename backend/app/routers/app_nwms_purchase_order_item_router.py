import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_purchase_order_item_schema import (
    PurchaseOrderItemCreate,
    PurchaseOrderItemUpdate,
    PurchaseOrderItemResponse,
    PurchaseOrderItemListResponse,
)
from app.services.app_nwms_purchase_order_item_service import (
    PurchaseOrderItemService,
    PurchaseOrderNotDraftError,
)

router = APIRouter(prefix="/purchase-order-items", tags=["purchase-order-items"])


@router.post("", response_model=PurchaseOrderItemResponse, status_code=status.HTTP_201_CREATED)
async def create_purchase_order_item(
    payload: PurchaseOrderItemCreate, db: DbDep, tenant_guid: TenantDep
):
    """Creates a new purchase order line item."""
    service = PurchaseOrderItemService(db)
    try:
        item = await service.create(payload, tenant_guid)
    except PurchaseOrderNotDraftError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    return item


@router.get("", response_model=list[PurchaseOrderItemListResponse])
async def list_purchase_order_items(
    db: DbDep,
    tenant_guid: TenantDep,
    po_guid: uuid.UUID | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists purchase order items for the current tenant."""
    service = PurchaseOrderItemService(db)
    items, _ = await service.list_items(tenant_guid, po_guid=po_guid, skip=skip, limit=limit)
    return items


@router.get("/{item_guid}", response_model=PurchaseOrderItemResponse)
async def get_purchase_order_item(item_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single purchase order item by GUID."""
    service = PurchaseOrderItemService(db)
    item = await service.get_by_guid(item_guid, tenant_guid)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order item not found"
        )
    return item


@router.patch("/{item_guid}", response_model=PurchaseOrderItemResponse)
async def update_purchase_order_item(
    item_guid: uuid.UUID, payload: PurchaseOrderItemUpdate, db: DbDep, tenant_guid: TenantDep
):
    """Updates a purchase order item's mutable fields."""
    service = PurchaseOrderItemService(db)
    try:
        item = await service.update(item_guid, tenant_guid, payload)
    except PurchaseOrderNotDraftError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order item not found"
        )
    return item


@router.delete("/{item_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_purchase_order_item(item_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a purchase order item."""
    service = PurchaseOrderItemService(db)
    try:
        deleted = await service.delete(item_guid, tenant_guid)
    except PurchaseOrderNotDraftError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order item not found"
        )
