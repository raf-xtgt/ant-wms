import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.dependencies import DbDep, TenantDep
from app.schemas.app_nwms_data_import_job_schema import (
    DataImportJobCreate,
    DataImportJobUpdate,
    DataImportJobResponse,
)
from app.services.app_nwms_data_import_job_service import DataImportJobService

router = APIRouter(prefix="/data-import-jobs", tags=["data-import-jobs"])


@router.post("", response_model=DataImportJobResponse, status_code=status.HTTP_201_CREATED)
async def create_data_import_job(payload: DataImportJobCreate, db: DbDep, tenant_guid: TenantDep):
    """Creates a new data import job record."""
    service = DataImportJobService(db)
    job = await service.create(payload, tenant_guid)
    return job


@router.get("", response_model=list[DataImportJobResponse])
async def list_data_import_jobs(
    db: DbDep,
    tenant_guid: TenantDep,
    status_filter: str | None = Query(default=None, alias="status"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists data import jobs for the current tenant."""
    service = DataImportJobService(db)
    jobs, _ = await service.list_jobs(tenant_guid, status=status_filter, skip=skip, limit=limit)
    return jobs


@router.get("/{job_guid}", response_model=DataImportJobResponse)
async def get_data_import_job(job_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single data import job by GUID."""
    service = DataImportJobService(db)
    job = await service.get_by_guid(job_guid, tenant_guid)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data import job not found")
    return job


@router.patch("/{job_guid}", response_model=DataImportJobResponse)
async def update_data_import_job(job_guid: uuid.UUID, payload: DataImportJobUpdate, db: DbDep, tenant_guid: TenantDep):
    """Updates a data import job's mutable fields."""
    service = DataImportJobService(db)
    job = await service.update(job_guid, tenant_guid, payload)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data import job not found")
    return job


@router.delete("/{job_guid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_data_import_job(job_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Deletes a data import job."""
    service = DataImportJobService(db)
    deleted = await service.delete(job_guid, tenant_guid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data import job not found")
