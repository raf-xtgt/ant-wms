import uuid
from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field

# Canonical GRN line fields a raw spreadsheet column can be mapped onto.
# `sku` and `quantity_received` are required — a mapping that omits either is
# rejected. `product_name` is only consulted when a SKU has to be created.
CANONICAL_FIELDS: tuple[str, ...] = (
    "sku",
    "product_name",
    "batch_number",
    "expiration_date",
    "quantity_received",
    "location_code",
)
REQUIRED_CANONICAL_FIELDS: tuple[str, ...] = ("sku", "quantity_received")


class GrnImportJobResponse(BaseModel):
    guid: uuid.UUID
    tenant_guid: uuid.UUID
    uploaded_by: uuid.UUID | None
    warehouse_guid: uuid.UUID
    grn_guid: uuid.UUID | None
    filename: str
    storage_path: str | None
    status: str
    mapping_json: dict[str, Any] | None
    validation_findings: dict[str, Any] | None
    created_date: datetime
    updated_date: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Import wizard step schemas
# ---------------------------------------------------------------------------


class ColumnPreviewResponse(BaseModel):
    """Step 1 — what the upload endpoint hands back for the mapping UI."""

    job_guid: uuid.UUID
    filename: str
    storage_path: str
    warehouse_guid: uuid.UUID
    headers: list[str]
    sample_rows: list[list[str]]


class MappingRequest(BaseModel):
    """Step 2 — raw column name → canonical field (or null to ignore the column)."""

    mapping: dict[str, str | None]


class ValidationIssue(BaseModel):
    row: int
    issue: str
    severity: str


class UnknownSku(BaseModel):
    """A syntactically fine SKU with no matching product for this tenant.

    Not an error — the wizard asks the user whether to create it or skip the row,
    which is why these are reported separately from `issues`.
    """

    row: int
    sku: str


class ValidationFindingsResponse(BaseModel):
    """Step 2 result — counts plus a capped sample of issues, never the full dataset."""

    job_guid: uuid.UUID
    total_rows: int
    valid_rows: int
    invalid_rows: int
    warning_rows: int
    issues: list[ValidationIssue]
    issues_truncated: bool
    unknown_skus: list[UnknownSku]


class CommitRequest(BaseModel):
    """Step 3 — the user's per-row answer for each unknown SKU (row → action).

    Rows omitted from the map are skipped, so an empty body imports only the rows
    whose SKUs already resolve.
    """

    unknown_sku_resolutions: dict[int, Literal["create", "skip"]] = Field(
        default_factory=dict
    )


class CommitResponse(BaseModel):
    """Step 3 result — drives the wizard's success banner."""

    job_guid: uuid.UUID
    grn_guid: uuid.UUID
    grn_number: str
    items_created: int
    products_created: int
    skipped_count: int
