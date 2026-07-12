import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_wh_layout_node_schema import (
    WhLayoutNodeCreate,
    WhLayoutNodeUpdate,
    WhLayoutNodeResponse,
    WhLayoutNodeSync,
)
from app.services.app_nwms_wh_layout_node_service import WhLayoutNodeService

router = APIRouter(prefix="/wh-layout-nodes", tags=["warehouse-layout-nodes"])


@router.post("", response_model=WhLayoutNodeResponse, status_code=status.HTTP_201_CREATED)
async def create_layout_node(payload: WhLayoutNodeCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new layout node on a floor."""
    service = WhLayoutNodeService(db)
    try:
        node = await service.create(payload, tenant_guid)
        return node
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("", response_model=list[WhLayoutNodeResponse])
async def list_layout_nodes(
    db: DbDep,
    tenant_guid: TenantDep,
    floor_guid: uuid.UUID | None = Query(default=None, description="Filter by floor"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists layout nodes for the current tenant, optionally filtered by floor."""
    service = WhLayoutNodeService(db)
    nodes, _ = await service.list_nodes(tenant_guid, floor_guid=floor_guid, skip=skip, limit=limit)
    return nodes


@router.get("/{node_guid}", response_model=WhLayoutNodeResponse)
async def get_layout_node(node_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single layout node by GUID."""
    service = WhLayoutNodeService(db)
    node = await service.get_by_guid(node_guid, tenant_guid)
    if node is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Layout node not found")
    return node


@router.patch("/{node_guid}", response_model=WhLayoutNodeResponse)
async def update_layout_node(node_guid: uuid.UUID, payload: WhLayoutNodeUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates a layout node's mutable fields."""
    service = WhLayoutNodeService(db)
    node = await service.update(node_guid, tenant_guid, payload)
    if node is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Layout node not found")
    return node


@router.delete("/{node_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_layout_node(node_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a layout node."""
    service = WhLayoutNodeService(db)
    deleted = await service.delete(node_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Layout node not found")


@router.post("/sync", response_model=list[WhLayoutNodeResponse])
async def sync_layout_nodes(
    payload: WhLayoutNodeSync,
    db: DbDep,
    tenant_guid: TenantDep,
):
    """Frictionless sync: drops existing layout nodes for a floor and replaces them."""
    service = WhLayoutNodeService(db)
    try:
        nodes = await service.sync_layout_nodes(
            floor_guid=payload.floor_guid,
            warehouse_guid=payload.warehouse_guid,
            tenant_guid=tenant_guid,
            payload=payload,
        )
        return nodes
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

