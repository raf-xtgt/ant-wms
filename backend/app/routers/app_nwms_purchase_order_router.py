import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_purchase_order_schema import (
    PurchaseOrderCreate,
    PurchaseOrderUpdate,
    PurchaseOrderResponse,
)
from app.services.app_nwms_purchase_order_service import (
    PurchaseOrderService,
    DuplicatePurchaseOrderError,
    PurchaseOrderAlreadyFinalizedError,
    PurchaseOrderFinalizedError,
)

router = APIRouter(prefix="/purchase-orders", tags=["purchase-orders"])


@router.post("", response_model=PurchaseOrderResponse, status_code=status.HTTP_201_CREATED)
async def create_purchase_order(payload: PurchaseOrderCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new purchase order."""
    service = PurchaseOrderService(db)
    try:
        po = await service.create(payload, tenant_guid)
        return po
    except DuplicatePurchaseOrderError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("", response_model=list[PurchaseOrderResponse])
async def list_purchase_orders(
    db: DbDep,
    tenant_guid: TenantDep,
    status_filter: str | None = Query(default=None, alias="status"),
    doc_status: str | None = Query(default=None, pattern="^(DRAFT|FINAL)$"),
    supplier_entity_guid: uuid.UUID | None = Query(default=None),
    warehouse_guid: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, description="Case-insensitive match on PO number"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists purchase orders for the current tenant."""
    service = PurchaseOrderService(db)
    pos, _ = await service.list_purchase_orders(
        tenant_guid,
        status=status_filter,
        doc_status=doc_status,
        supplier_entity_guid=supplier_entity_guid,
        warehouse_guid=warehouse_guid,
        search=search,
        skip=skip,
        limit=limit,
    )
    return pos


@router.get("/{po_guid}", response_model=PurchaseOrderResponse)
async def get_purchase_order(po_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single purchase order by GUID."""
    service = PurchaseOrderService(db)
    po = await service.get_by_guid(po_guid, tenant_guid)
    if po is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found")
    return po


@router.post("/{po_guid}/finalize", response_model=PurchaseOrderResponse)
async def finalize_purchase_order(po_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Finalizes a Draft purchase order, locking its line items.

    Unlike a GRN finalize, this creates no downstream stock — a PO is an
    expectation that goods will arrive, not a record that they did.
    """
    service = PurchaseOrderService(db)
    try:
        po = await service.finalize(po_guid, tenant_guid)
    except PurchaseOrderAlreadyFinalizedError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    if po is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found")
    return po


@router.patch("/{po_guid}", response_model=PurchaseOrderResponse)
async def update_purchase_order(
    po_guid: uuid.UUID, payload: PurchaseOrderUpdate, db: DbDep, tenant_guid: TenantDep
):
    """Updates a Draft purchase order's mutable fields."""
    service = PurchaseOrderService(db)
    try:
        po = await service.update(po_guid, tenant_guid, payload)
    except PurchaseOrderFinalizedError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    if po is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found")
    return po


@router.delete("/{po_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_purchase_order(po_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a Draft purchase order."""
    service = PurchaseOrderService(db)
    try:
        deleted = await service.delete(po_guid, tenant_guid)
    except PurchaseOrderFinalizedError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found")
