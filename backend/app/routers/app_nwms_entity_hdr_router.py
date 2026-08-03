import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_entity_hdr_schema import (
    EntityHdrCreate,
    EntityHdrUpdate,
    EntityHdrResponse,
)
from app.services.app_nwms_entity_hdr_service import EntityHdrService

router = APIRouter(prefix="/entities", tags=["entities"])


@router.post("", response_model=EntityHdrResponse, status_code=status.HTTP_201_CREATED)
async def create_entity(payload: EntityHdrCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new supplier or buyer for the current tenant."""
    service = EntityHdrService(db)
    entity = await service.create(payload, tenant_guid)
    return entity


@router.get("", response_model=list[EntityHdrResponse])
async def list_entities(
    db: DbDep,
    tenant_guid: TenantDep,
    entity_type: str | None = Query(default=None, pattern="^(SUPPLIER|BUYER)$"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists entities for the current tenant, optionally narrowed to one type."""
    service = EntityHdrService(db)
    entities, _ = await service.list_entities(
        tenant_guid,
        entity_type=entity_type,
        skip=skip,
        limit=limit,
    )
    return entities


@router.get("/{entity_guid}", response_model=EntityHdrResponse)
async def get_entity(entity_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single entity by GUID."""
    service = EntityHdrService(db)
    entity = await service.get_by_guid(entity_guid, tenant_guid)
    if entity is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entity not found")
    return entity


@router.patch("/{entity_guid}", response_model=EntityHdrResponse)
async def update_entity(
    entity_guid: uuid.UUID, payload: EntityHdrUpdate, db: DbDep, tenant_guid: TenantDep
):
    """Updates an entity's mutable fields."""
    service = EntityHdrService(db)
    entity = await service.update(entity_guid, tenant_guid, payload)
    if entity is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entity not found")
    return entity


@router.delete("/{entity_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_entity(entity_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes an entity."""
    service = EntityHdrService(db)
    deleted = await service.delete(entity_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entity not found")
