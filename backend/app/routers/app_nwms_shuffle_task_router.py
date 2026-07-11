import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_shuffle_task_schema import (
    ShuffleTaskCreate,
    ShuffleTaskUpdate,
    ShuffleTaskResponse,
)
from app.services.app_nwms_shuffle_task_service import ShuffleTaskService

router = APIRouter(prefix="/shuffle-tasks", tags=["shuffle-tasks"])


@router.post("", response_model=ShuffleTaskResponse, status_code=status.HTTP_201_CREATED)
async def create_shuffle_task(payload: ShuffleTaskCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new shuffle/relocation task."""
    service = ShuffleTaskService(db)
    task = await service.create(payload, tenant_guid)
    return task


@router.get("", response_model=list[ShuffleTaskResponse])
async def list_shuffle_tasks(
    db: DbDep,
    tenant_guid: TenantDep,
    warehouse_guid: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists shuffle tasks for the current tenant."""
    service = ShuffleTaskService(db)
    tasks, _ = await service.list_tasks(
        tenant_guid, warehouse_guid=warehouse_guid, status=status_filter, skip=skip, limit=limit
    )
    return tasks


@router.get("/{task_guid}", response_model=ShuffleTaskResponse)
async def get_shuffle_task(task_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single shuffle task by GUID."""
    service = ShuffleTaskService(db)
    task = await service.get_by_guid(task_guid, tenant_guid)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shuffle task not found")
    return task


@router.patch("/{task_guid}", response_model=ShuffleTaskResponse)
async def update_shuffle_task(task_guid: uuid.UUID, payload: ShuffleTaskUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates a shuffle task's mutable fields."""
    service = ShuffleTaskService(db)
    task = await service.update(task_guid, tenant_guid, payload)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shuffle task not found")
    return task


@router.delete("/{task_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_shuffle_task(task_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a shuffle task."""
    service = ShuffleTaskService(db)
    deleted = await service.delete(task_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shuffle task not found")
