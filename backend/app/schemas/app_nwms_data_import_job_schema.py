import uuid
from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field

# Canonical product/inventory fields a raw spreadsheet column can be mapped onto.
# `sku` and `name` are required — a mapping that omits either is rejected.
CANONICAL_FIELDS: tuple[str, ...] = (
    "sku",
    "name",
    "description",
    "category",
    "unit_cost",
    "reorder_point",
    "quantity_on_hand",
)
REQUIRED_CANONICAL_FIELDS: tuple[str, ...] = ("sku", "name")


class DataImportJobBase(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)


class DataImportJobCreate(DataImportJobBase):
    uploaded_by: uuid.UUID | None = None
    raw_dataset_urn: str | None = Field(default=None, max_length=255)
    storage_path: str | None = Field(default=None, max_length=500)
    warehouse_guid: uuid.UUID | None = None


class DataImportJobUpdate(BaseModel):
    status: str | None = Field(
        default=None, pattern="^(uploaded|mapping|validating|confirmed|completed|failed)$"
    )
    mapping_json: dict[str, Any] | None = None
    validation_findings: dict[str, Any] | None = None
    generated_script_path: str | None = Field(default=None, max_length=255)
    process_urn: str | None = Field(default=None, max_length=255)
    raw_dataset_urn: str | None = Field(default=None, max_length=255)
    storage_path: str | None = Field(default=None, max_length=500)
    warehouse_guid: uuid.UUID | None = None


class DataImportJobResponse(DataImportJobBase):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    uploaded_by: uuid.UUID | None
    raw_dataset_urn: str | None
    storage_path: str | None
    warehouse_guid: uuid.UUID | None
    status: str
    mapping_json: dict[str, Any] | None
    validation_findings: dict[str, Any] | None
    generated_script_path: str | None
    process_urn: str | None
    created_date: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Import wizard step schemas
# ---------------------------------------------------------------------------


class ColumnPreviewResponse(BaseModel):
    """Step 1 — what the upload endpoint hands back for the mapping UI."""

    job_guid: uuid.UUID
    filename: str
    storage_path: str
    headers: list[str]
    sample_rows: list[list[str]]


class MappingRequest(BaseModel):
    """Step 2 — raw column name → canonical field (or null to ignore the column)."""

    mapping: dict[str, str | None]


class ValidationIssue(BaseModel):
    row: int
    issue: str
    severity: str


class ValidationFindingsResponse(BaseModel):
    """Step 2 result — counts plus a capped sample of issues, never the full dataset."""

    job_guid: uuid.UUID
    total_rows: int
    valid_rows: int
    invalid_rows: int
    warning_rows: int
    issues: list[ValidationIssue]
    issues_truncated: bool


class CommitResponse(BaseModel):
    """Step 3 result — drives the wizard's success banner."""

    job_guid: uuid.UUID
    imported: int
    skipped: int
    products_created: int
    products_updated: int
    putaway_tasks_created: int
