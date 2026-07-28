import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_picking_step_schema import (
    PickingStepCreate,
    PickingStepUpdate,
    PickingStepResponse,
    PickingStepMarkPickedRequest,
    PickingStepMarkPickedResponse,
)
from app.services.app_nwms_picking_step_service import (
    PickingStepService,
    StepAlreadyCompletedError,
)

router = APIRouter(prefix="/picking-steps", tags=["picking-steps"])


@router.post("", response_model=PickingStepResponse, status_code=status.HTTP_201_CREATED)
async def create_picking_step(payload: PickingStepCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new picking step in a route."""
    service = PickingStepService(db)
    step = await service.create(payload, tenant_guid)
    return step


@router.get("", response_model=list[PickingStepResponse])
async def list_picking_steps(
    db: DbDep,
    tenant_guid: TenantDep,
    route_guid: uuid.UUID | None = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists picking steps for the current tenant."""
    service = PickingStepService(db)
    steps, _ = await service.list_steps(tenant_guid, route_guid=route_guid, skip=skip, limit=limit)
    return steps


@router.get("/{step_guid}", response_model=PickingStepResponse)
async def get_picking_step(step_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single picking step by GUID."""
    service = PickingStepService(db)
    step = await service.get_by_guid(step_guid, tenant_guid)
    if step is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Picking step not found")
    return step


@router.patch("/{step_guid}", response_model=PickingStepResponse)
async def update_picking_step(step_guid: uuid.UUID, payload: PickingStepUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates a picking step's mutable fields."""
    service = PickingStepService(db)
    step = await service.update(step_guid, tenant_guid, payload)
    if step is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Picking step not found")
    return step


@router.delete("/{step_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_picking_step(step_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a picking step."""
    service = PickingStepService(db)
    deleted = await service.delete(step_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Picking step not found")


@router.post("/{step_guid}/mark-picked", response_model=PickingStepMarkPickedResponse)
async def mark_step_picked(
    step_guid: uuid.UUID,
    payload: PickingStepMarkPickedRequest,
    db: DbDep,
    tenant_guid: TenantDep,
):
    """Records the quantity a picker actually took for this step."""
    service = PickingStepService(db)
    try:
        step = await service.mark_picked(
            step_guid, tenant_guid, payload.quantity_actually_picked
        )
    except StepAlreadyCompletedError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    if step is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Picking step not found")
    return step
