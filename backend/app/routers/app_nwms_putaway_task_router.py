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
    SuggestPendingLocationsResponse,
)
from app.services.app_nwms_putaway_task_service import (
    PendingSuggestion,
    PutawayTaskService,
    PutawayTaskStateError,
)

router = APIRouter(prefix="/putaway-tasks", tags=["putaway-tasks"])


def _build_suggest_response(pending: PendingSuggestion) -> SuggestLocationResponse:
    """Assembles one agent suggestion into its response body.

    Shared by the single-task and batch suggest endpoints. It reads only the
    detached snapshot — a plain UUID plus the two unmapped transients the service
    attaches — never the ORM row. That is what makes it safe for the batch
    endpoint, where a later task's failure rolls back and expires every mapped
    attribute on every instance in the session, including the tasks that already
    succeeded; touching one from a plain coroutine would fire an implicit lazy
    load and raise `MissingGreenlet`.

    The agent's own output already carries the location code, resolved by the
    candidate query it scored, so no lookup is needed here.
    """
    publish = pending.publish
    datahub_summary = None
    if publish is not None:
        datahub_summary = DataHubPutawayPublishSummary(
            status=publish.status,
            document_urn=publish.document_urn,
            error=publish.error,
        )

    suggestion = pending.suggestion

    return SuggestLocationResponse(
        guid=pending.task_guid,
        suggested_location_guid=suggestion.location_guid,
        suggested_location_code=suggestion.location_code,
        # Persisted as 0–100, so mirror the service's own conversion.
        ai_confidence=round(suggestion.confidence * 100, 2),
        ai_allocation_rationale=suggestion.rationale,
        pick_path_cost=suggestion.pick_path_cost,
        demand_tag=suggestion.demand_tag,
        consolidation=suggestion.consolidation,
        candidates_evaluated=suggestion.candidates_evaluated,
        datahub=datahub_summary,
    )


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


# Declared above /{task_guid} so the literal "suggest-pending" segment isn't
# swallowed by the path parameter.
@router.post("/suggest-pending", response_model=SuggestPendingLocationsResponse)
async def suggest_pending_putaway_locations(db: DbDep, tenant_guid: TenantDep):
    """Run the Putaway Planner Agent over every pending, unsuggested task.

    Auto-fired by the inventory and GRN upload wizards right after commit, so
    the Data Engineer Agent hands off to the Putaway Planner without a per-task
    click. Blocking and capped — see the service method and PRD FR-3.5.12.

    Always 200: a task that fails is reported in `failed`, not raised, so one bad
    row can't take down the wizard's success screen. Not atomic either — each
    task commits on its own, so the successes stand even alongside a failure.
    """
    service = PutawayTaskService(db)
    suggestions, failed = await service.suggest_pending_locations(tenant_guid)

    suggested = [_build_suggest_response(pending) for pending in suggestions]

    return SuggestPendingLocationsResponse(
        processed=len(suggested) + len(failed),
        suggested=suggested,
        failed=failed,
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

    return _build_suggest_response(
        PendingSuggestion(
            task_guid=task_guid,
            suggestion=getattr(task, "_suggestion", None),
            publish=getattr(task, "_datahub_publish", None),
        )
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
