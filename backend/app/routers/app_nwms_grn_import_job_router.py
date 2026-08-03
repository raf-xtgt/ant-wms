import uuid

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status

from app.dependencies import ActiveUserDep, DbDep, TenantDep
from app.schemas.app_nwms_grn_import_job_schema import (
    ColumnPreviewResponse,
    CommitRequest,
    CommitResponse,
    GrnImportJobResponse,
    GrnMappingProposalResponse,
    MappingRequest,
    ValidationFindingsResponse,
)
from app.services.app_nwms_grn_import_job_service import (
    EmptyFileError,
    GrnImportJobService,
    GrnImportJobStateError,
    GrnPurchaseOrderMissingError,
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
    po_number: str | None = Form(default=None),
    file: UploadFile = File(...),
):
    """Step 1 — stores the raw .csv/.xlsx upload and returns a column preview.

    A `po_number` marks the file as a receipt against that purchase order, which
    is what makes commit gate its lines on the 2-way match. It is resolved here
    and now: a number that does not exist is a 409 with nothing created, never a
    silently unlinked upload that receives every line unmatched.
    """
    service = GrnImportJobService(db)
    content = await file.read()
    try:
        job, headers, sample_rows = await service.upload_and_preview(
            filename=file.filename or "",
            content=content,
            warehouse_guid=warehouse_guid,
            tenant_guid=tenant_guid,
            uploaded_by=current_user.guid,
            po_number=po_number,
        )
    except UnsupportedFileTypeError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except EmptyFileError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except GrnPurchaseOrderMissingError as e:
        # Same status the manual path answers when a linked PO cannot be
        # resolved — one failure, one meaning, one code.
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except StorageError as e:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(e))

    return ColumnPreviewResponse(
        job_guid=job.guid,
        filename=job.filename,
        storage_path=job.storage_path or "",
        warehouse_guid=job.warehouse_guid,
        po_guid=job.po_guid,
        headers=headers,
        sample_rows=sample_rows,
    )


@router.post("/{job_guid}/propose-mapping", response_model=GrnMappingProposalResponse)
async def propose_grn_mapping(job_guid: uuid.UUID, db: DbDep, tenant_guid: TenantDep):
    """Step 1.5 — the GRN Data Engineer Agent proposes what each column means.

    Persists nothing. The returned `mapping` is exactly what `/validate` accepts
    and `unknown_sku_resolutions` is exactly what `/commit` accepts, so the
    wizard pre-fills both and a human confirms or corrects them before anything
    is written — the checkpoint this agent feeds into rather than replaces
    (agent_specifications.md §2 step 7).

    On a PO-linked job the unknown-SKU half comes back empty by construction:
    matching answers that question deterministically, so there is nothing here
    for a model to usefully propose.
    """
    from app.agents.data_engineer import GrnProposalParseError

    service = GrnImportJobService(db)
    try:
        result = await service.propose_mapping(job_guid, tenant_guid)
    except (EmptyFileError, UnsupportedFileTypeError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except GrnImportJobStateError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except GrnPurchaseOrderMissingError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except StorageError as e:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(e))
    except GrnProposalParseError as e:
        # The agent answered but not in the agreed shape. That is an upstream
        # failure, not a bad request — the human can still map by hand.
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(e))

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="GRN import job not found"
        )

    job, proposal = result
    return GrnMappingProposalResponse(
        job_guid=job_guid,
        mapping=proposal.as_mapping_json(),
        mappings=[item.model_dump() for item in proposal.mappings],
        unmatched_columns=[item.model_dump() for item in proposal.unmatched_columns],
        unknown_sku_proposals=[
            item.model_dump() for item in proposal.unknown_sku_proposals
        ],
        unknown_sku_resolutions=proposal.as_unknown_sku_resolutions(),
        po_guid=job.po_guid,
        prior_mapping_note=proposal.prior_mapping_note,
        prior_raw_upload_urns=proposal.prior_raw_upload_urns,
        overall_confidence=proposal.overall_confidence,
        narrative=proposal.narrative,
        tool_calls=[item.model_dump() for item in proposal.tool_calls],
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
    """Step 3 — writes one finalized GRN plus its inventory and putaway tasks.

    When the job has a linked PO the 2-way match runs first and decides which
    lines are allowed to become stock, so a receiving exception never reaches
    putaway. The caller is the human who confirmed the mapping, so they are
    recorded as the approver on the DataHub entities this commit produces.
    """
    approver_urn, approver_label = _approver(current_user)
    service = GrnImportJobService(db)
    try:
        result = await service.commit_import(
            job_guid,
            tenant_guid,
            uploaded_by=current_user.guid,
            unknown_sku_resolutions=payload.unknown_sku_resolutions,
            approver_urn=approver_urn,
            approver_label=approver_label,
        )
    except InvalidMappingError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except (EmptyFileError, UnsupportedFileTypeError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except GrnImportJobStateError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except GrnPurchaseOrderMissingError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    except StorageError as e:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(e))

    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="GRN import job not found")

    return CommitResponse(job_guid=job_guid, **result)
