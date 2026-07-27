import uuid

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status

from app.dependencies import ActiveUserDep, DbDep, TenantDep
from app.schemas.app_nwms_grn_import_job_schema import (
    ColumnPreviewResponse,
    CommitRequest,
    CommitResponse,
    GrnImportJobResponse,
    MappingRequest,
    ValidationFindingsResponse,
)
from app.services.app_nwms_grn_import_job_service import (
    EmptyFileError,
    GrnImportJobService,
    GrnImportJobStateError,
    InvalidMappingError,
    UnsupportedFileTypeError,
)
from app.services.storage_service import StorageError

router = APIRouter(prefix="/grn-import-jobs", tags=["grn-import-jobs"])


@router.get("", response_model=list[GrnImportJobResponse])
async def list_grn_import_jobs(
    db: DbDep,
    tenant_guid: TenantDep,
    status_filter: str | None = Query(default=None, alias="status"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
):
    """Lists GRN import jobs for the current tenant."""
    service = GrnImportJobService(db)
    jobs, _ = await service.list_jobs(tenant_guid, status=status_filter, skip=skip, limit=limit)
    return jobs


@router.get("/{job_guid}", response_model=GrnImportJobResponse)
async def get_grn_import_job(job_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Retrieves a single GRN import job by GUID."""
    service = GrnImportJobService(db)
    job = await service.get_by_guid(job_guid, tenant_guid)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GRN import job not found")
    return job


# ---------------------------------------------------------------------------
# GRN upload wizard
#
# The uploaded file in Supabase Storage is the only staging artifact — validate
# and commit each re-download it and stream through the rows.
# ---------------------------------------------------------------------------


@router.post("/upload", response_model=ColumnPreviewResponse, status_code=status.HTTP_201_CREATED)
async def upload_grn_file(
    db: DbDep,
    tenant_guid: TenantDep,
    current_user: ActiveUserDep,
    warehouse_guid: uuid.UUID = Form(...),
    file: UploadFile = File(...),
):
    """Step 1 — stores the raw .csv/.xlsx upload and returns a column preview."""
    service = GrnImportJobService(db)
    content = await file.read()
    try:
        job, headers, sample_rows = await service.upload_and_preview(
            filename=file.filename or "",
            content=content,
            warehouse_guid=warehouse_guid,
            tenant_guid=tenant_guid,
            uploaded_by=current_user.guid,
        )
    except UnsupportedFileTypeError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except EmptyFileError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except StorageError as e:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(e))

    return ColumnPreviewResponse(
        job_guid=job.guid,
        filename=job.filename,
        storage_path=job.storage_path or "",
        warehouse_guid=job.warehouse_guid,
        headers=headers,
        sample_rows=sample_rows,
    )


@router.post("/{job_guid}/validate", response_model=ValidationFindingsResponse)
async def validate_grn_mapping(
    job_guid: uuid.UUID,
    payload: MappingRequest,
    db: DbDep,
    tenant_guid: TenantDep,
):
    """Step 2 — applies the column mapping and validates every row in the file."""
    service = GrnImportJobService(db)
    try:
        findings = await service.validate_mapping(job_guid, tenant_guid, payload.mapping)
    except InvalidMappingError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except (EmptyFileError, UnsupportedFileTypeError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except GrnImportJobStateError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except StorageError as e:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(e))

    if findings is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GRN import job not found")

    return ValidationFindingsResponse(job_guid=job_guid, **findings)


@router.post("/{job_guid}/commit", response_model=CommitResponse)
async def commit_grn_import(
    job_guid: uuid.UUID,
    payload: CommitRequest,
    db: DbDep,
    tenant_guid: TenantDep,
    current_user: ActiveUserDep,
):
    """Step 3 — writes one finalized GRN plus its inventory and putaway tasks."""
    service = GrnImportJobService(db)
    try:
        result = await service.commit_import(
            job_guid,
            tenant_guid,
            uploaded_by=current_user.guid,
            unknown_sku_resolutions=payload.unknown_sku_resolutions,
        )
    except InvalidMappingError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except (EmptyFileError, UnsupportedFileTypeError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except GrnImportJobStateError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except StorageError as e:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(e))

    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GRN import job not found")

    return CommitResponse(job_guid=job_guid, **result)
