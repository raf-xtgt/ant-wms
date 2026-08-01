import uuid

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status

from app.dependencies import ActiveUserDep, DbDep, TenantDep
from app.schemas.app_nwms_data_import_job_schema import (
    ColumnPreviewResponse,
    CommitResponse,
    DataImportJobCreate,
    DataImportJobUpdate,
    DataImportJobResponse,
    MappingProposalResponse,
    MappingRequest,
    ValidationFindingsResponse,
)
from app.services.app_nwms_data_import_job_service import (
    DataImportJobService,
    EmptyFileError,
    ImportJobStateError,
    InvalidMappingError,
    UnsupportedFileTypeError,
)
from app.services.storage_service import StorageError


def _approver(user) -> tuple[str, str]:
    """The DataHub actor for the human confirming an import.

    Keyed on email rather than guid so the owner shown in the catalog is a person
    a reviewer recognises, matching how DataHub names corpusers elsewhere.
    """
    label = user.email or str(user.guid)
    return f"urn:li:corpuser:{label}", label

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


# ---------------------------------------------------------------------------
# Inventory upload wizard
#
# The uploaded file in Supabase Storage is the only staging artifact — validate
# and commit each re-download it and stream through the rows.
# ---------------------------------------------------------------------------


@router.post("/upload", response_model=ColumnPreviewResponse, status_code=status.HTTP_201_CREATED)
async def upload_inventory_file(
    db: DbDep,
    tenant_guid: TenantDep,
    current_user: ActiveUserDep,
    warehouse_guid: uuid.UUID = Form(...),
    file: UploadFile = File(...),
):
    """Step 1 — stores the raw .csv/.xlsx upload and returns a column preview."""
    service = DataImportJobService(db)
    content = await file.read()
    try:
        job, headers, sample_rows = await service.upload_and_preview(
            filename=file.filename or "",
            content=content,
            tenant_guid=tenant_guid,
            uploaded_by=current_user.guid,
            warehouse_guid=warehouse_guid,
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
        headers=headers,
        sample_rows=sample_rows,
    )


@router.post("/{job_guid}/propose-mapping", response_model=MappingProposalResponse)
async def propose_inventory_mapping(job_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Step 1.5 — the Data Engineer Agent proposes what each column means.

    Persists nothing. The returned `mapping` is exactly what `/validate` accepts,
    so the wizard pre-fills its dropdowns with it and a human confirms or corrects
    them before anything is written — the checkpoint this agent feeds into rather
    than replaces (agent_specifications.md §2 step 7).
    """
    from app.agents.data_engineer import ProposalParseError

    service = DataImportJobService(db)
    try:
        result = await service.propose_mapping(job_guid, tenant_guid)
    except (EmptyFileError, UnsupportedFileTypeError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ImportJobStateError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except StorageError as e:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(e))
    except ProposalParseError as e:
        # The agent answered but not in the agreed shape. That is an upstream
        # failure, not a bad request — the human can still map by hand.
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(e))

    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data import job not found")

    _job, proposal = result
    return MappingProposalResponse(
        job_guid=job_guid,
        mapping=proposal.as_mapping_json(),
        mappings=[item.model_dump() for item in proposal.mappings],
        unmatched_columns=[item.model_dump() for item in proposal.unmatched_columns],
        prior_mapping_note=proposal.prior_mapping_note,
        prior_raw_upload_urns=proposal.prior_raw_upload_urns,
        overall_confidence=proposal.overall_confidence,
        narrative=proposal.narrative,
        tool_calls=[item.model_dump() for item in proposal.tool_calls],
    )


@router.post("/{job_guid}/validate", response_model=ValidationFindingsResponse)
async def validate_inventory_mapping(
    job_guid: uuid.UUID,
    payload: MappingRequest,
    db: DbDep,
    tenant_guid: TenantDep,
):
    """Step 2 — applies the column mapping and validates every row in the file."""
    service = DataImportJobService(db)
    try:
        findings = await service.validate_mapping(job_guid, tenant_guid, payload.mapping)
    except InvalidMappingError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except (EmptyFileError, UnsupportedFileTypeError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ImportJobStateError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except StorageError as e:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(e))

    if findings is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data import job not found")

    return ValidationFindingsResponse(job_guid=job_guid, **findings)


@router.post("/{job_guid}/commit", response_model=CommitResponse)
async def commit_inventory_import(
    job_guid: uuid.UUID,
    db: DbDep,
    tenant_guid: TenantDep,
    current_user: ActiveUserDep,
):
    """Step 3 — writes products and inventory for every valid row.

    The caller is the human who confirmed the mapping, so they are recorded as the
    approver on the DataHub entities this commit produces.
    """
    approver_urn, approver_label = _approver(current_user)
    service = DataImportJobService(db)
    try:
        counters = await service.commit_import(
            job_guid,
            tenant_guid,
            approver_urn=approver_urn,
            approver_label=approver_label,
        )
    except InvalidMappingError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except (EmptyFileError, UnsupportedFileTypeError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ImportJobStateError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except StorageError as e:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(e))

    if counters is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data import job not found")

    return CommitResponse(job_guid=job_guid, **counters)
