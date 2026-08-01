import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import ActiveUserDep, DbDep, TenantDep
from app.schemas.app_nwms_putaway_task_schema import (
    ConfirmPlacementRequest,
    DataHubPutawayPublishSummary,
    PutawayTaskBoardResponse,
    PutawayTaskCreate,
    PutawayTaskUpdate,
    PutawayTaskResponse,
    SuggestLocationResponse,
)
from app.services.app_nwms_putaway_task_service import PutawayTaskService, PutawayTaskStateError

router = APIRouter(prefix="/putaway-tasks", tags=["putaway-tasks"])


@router.post("", response_model=PutawayTaskResponse, status_code=status.HTTP_201_CREATED)
async def create_putaway_task(payload: PutawayTaskCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new putaway (storage placement) task."""
    service = PutawayTaskService(db)
    task = await service.create(payload, tenant_guid)
    return task


@router.get("", response_model=list[PutawayTaskResponse])
async def list_putaway_tasks(
    db: DbDep,
    tenant_guid: TenantDep,
    warehouse_guid: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    source: str | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists putaway tasks for the current tenant."""
    service = PutawayTaskService(db)
    tasks, _ = await service.list_tasks(
        tenant_guid,
        warehouse_guid=warehouse_guid,
        status=status_filter,
        source=source,
        skip=skip,
        limit=limit,
    )
    return tasks


# Declared above /{task_guid} so the literal "board" segment isn't swallowed by
# the path parameter.
@router.get("/board", response_model=PutawayTaskBoardResponse)
async def get_putaway_board(
    db: DbDep,
    tenant_guid: TenantDep,
    warehouse_guid: uuid.UUID | None = Query(default=None),
    source: str | None = Query(default=None),
    search: str | None = Query(default=None, description="Case-insensitive match on product SKU or name"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists putaway tasks joined with product and location display fields."""
    service = PutawayTaskService(db)
    return await service.get_board(
        tenant_guid,
        warehouse_guid=warehouse_guid,
        source=source,
        search=search,
        skip=skip,
        limit=limit,
    )


@router.get("/{task_guid}", response_model=PutawayTaskResponse)
async def get_putaway_task(task_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single putaway task by GUID."""
    service = PutawayTaskService(db)
    task = await service.get_by_guid(task_guid, tenant_guid)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Putaway task not found")
    return task


@router.patch("/{task_guid}", response_model=PutawayTaskResponse)
async def update_putaway_task(task_guid: uuid.UUID, payload: PutawayTaskUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates a putaway task's mutable fields."""
    service = PutawayTaskService(db)
    task = await service.update(task_guid, tenant_guid, payload)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Putaway task not found")
    return task


@router.delete("/{task_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_putaway_task(task_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a putaway task."""
    service = PutawayTaskService(db)
    deleted = await service.delete(task_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Putaway task not found")


@router.post("/{task_guid}/suggest-location", response_model=SuggestLocationResponse)
async def suggest_putaway_location(
    task_guid: uuid.UUID,
    db: DbDep,
    tenant_guid: TenantDep,
):
    """Run the Putaway Planner Agent to suggest a storage location for this task.

    Pre-fills suggested_location_guid / ai_confidence / ai_allocation_rationale.
    Status stays 'pending' — a human still confirms via the Assign Location action.
    """
    service = PutawayTaskService(db)
    try:
        task = await service.suggest_location(task_guid, tenant_guid)
    except PutawayTaskStateError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Putaway task not found")

    # Read the publish result from the transient attribute set by the service.
    publish = getattr(task, "_datahub_publish", None)
    datahub_summary = None
    if publish is not None:
        datahub_summary = DataHubPutawayPublishSummary(
            status=publish.status,
            document_urn=publish.document_urn,
            error=publish.error,
        )

    # Resolve the suggested location code for the response.
    location_code = None
    if task.suggested_location_guid:
        from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
        from sqlalchemy import select

        loc_result = await db.execute(
            select(WhLayoutNodeLocation.location_code).where(
                WhLayoutNodeLocation.guid == task.suggested_location_guid
            )
        )
        location_code = loc_result.scalar_one_or_none()

    # The fields that only exist on the agent's output, not on the PutawayTask
    # row itself — see the transient `_suggestion` attribute the service attaches.
    suggestion = getattr(task, "_suggestion", None)

    return SuggestLocationResponse(
        guid=task.guid,
        suggested_location_guid=task.suggested_location_guid,
        suggested_location_code=location_code,
        ai_confidence=float(task.ai_confidence) if task.ai_confidence is not None else 0.0,
        ai_allocation_rationale=task.ai_allocation_rationale or "",
        pick_path_cost=suggestion.pick_path_cost if suggestion else 0.0,
        demand_tag=suggestion.demand_tag if suggestion else None,
        consolidation=suggestion.consolidation if suggestion else False,
        candidates_evaluated=suggestion.candidates_evaluated if suggestion else 0,
        datahub=datahub_summary,
    )


@router.post("/{task_guid}/confirm-placement", response_model=PutawayTaskResponse)
async def confirm_putaway_placement(
    task_guid: uuid.UUID,
    db: DbDep,
    tenant_guid: TenantDep,
    current_user: ActiveUserDep,
    payload: ConfirmPlacementRequest | None = None,
):
    """Confirms a task's physical placement and locates its inventory."""
    service = PutawayTaskService(db)
    try:
        task = await service.confirm_placement(
            task_guid,
            tenant_guid,
            current_user_guid=current_user.guid,
            location_guid_override=payload.location_guid if payload else None,
        )
    except PutawayTaskStateError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Putaway task not found")
    return task
