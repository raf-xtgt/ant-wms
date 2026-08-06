import logging
import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_shuffle_task_schema import (
    ShuffleTaskBoardResponse,
    ShuffleTaskCreate,
    ShuffleTaskUpdate,
    ShuffleTaskResponse,
)
from app.services.app_nwms_shuffle_task_service import ShuffleTaskService

logger = logging.getLogger(__name__)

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


# Declared above /{task_guid} so the literal "board" segment isn't swallowed by
# the path parameter.
@router.get("/board", response_model=ShuffleTaskBoardResponse)
async def get_shuffle_board(
    db: DbDep,
    tenant_guid: TenantDep,
    warehouse_guid: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, description="Case-insensitive match on product SKU or name"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists shuffle tasks joined with product and location display fields.

    The status counts always span every status, even when `status` narrows the
    page — they're facets, not a summary of the current filter.
    """
    service = ShuffleTaskService(db)
    return await service.get_board(
        tenant_guid,
        warehouse_guid=warehouse_guid,
        status=status_filter,
        search=search,
        skip=skip,
        limit=limit,
    )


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


@router.post("/{task_guid}/complete", response_model=ShuffleTaskResponse)
async def complete_shuffle_task(task_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Complete a shuffle task: moves it to 'completed' status and clears
    reslot-candidate tag from the SKU entity in DataHub.

    Rejects with 409 if the task is not in 'pending' status.
    """
    service = ShuffleTaskService(db)
    task = await service.get_by_guid(task_guid, tenant_guid)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shuffle task not found")

    if task.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Task must be in 'pending' status to complete, currently '{task.status}'",
        )

    # Transition to completed
    task.status = "completed"
    await db.commit()
    await db.refresh(task)

    # Clear reslot-candidate tag in DataHub (best-effort, non-blocking)
    try:
        from app.services.datahub_optimization_publisher import DataHubOptimizationPublisher
        from app.models.app_nwms_product_model import Product
        from sqlalchemy import select as sa_select

        # Look up the product's SKU and current demand tag
        prod_result = await db.execute(
            sa_select(Product.sku, Product.name, Product.demand_classification).where(
                Product.guid == task.product_guid,
                Product.tenant_guid == tenant_guid,
            )
        )
        prod_row = prod_result.one_or_none()
        if prod_row:
            publisher = DataHubOptimizationPublisher()
            publisher.complete_task_tags(
                tenant_guid=tenant_guid,
                sku=prod_row.sku,
                product_name=prod_row.name,
                existing_demand_tag=prod_row.demand_classification,
            )
    except Exception:
        # DataHub tag clearing is best-effort — don't fail the completion, but
        # a silent failure here is exactly the kind of thing that leaves a
        # reslot-candidate tag dangling with no trace of why. Log it.
        logger.warning(
            "Failed to clear reslot tags in DataHub for task %s", task_guid, exc_info=True
        )

    return task
