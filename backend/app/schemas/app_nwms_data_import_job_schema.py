import uuid
from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field

# Canonical product/inventory fields a raw spreadsheet column can be mapped onto.
# `sku` and `name` are required — a mapping that omits either is rejected.
#
# `location_code` is optional and matches the same-named field the GRN pipeline
# already accepts. It exists so the referential quality check in
# agent_specifications.md §2 step 6 has something to check: a supplied bin code is
# looked up in app_nwms_wh_layout_node_location, and stock with a valid one is
# committed already placed instead of unlocated.
CANONICAL_FIELDS: tuple[str, ...] = (
    "sku",
    "name",
    "description",
    "category",
    "unit_cost",
    "reorder_point",
    "quantity_on_hand",
    "location_code",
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


class CodegenSummary(BaseModel):
    """What the code-generation step produced (agent_specifications.md §3).

    Reported separately from its parent because it fails separately: the script
    goes to storage and the process entity goes to GMS, so "script stored, entity
    missing" is a real and distinct outcome.
    """

    status: str
    script_path: str | None = None
    process_urn: str | None = None
    flow_urn: str | None = None
    lineage_edges: int = 0
    lineage_targets: list[str] = Field(default_factory=list)
    error: str | None = None


class DataHubPublishSummary(BaseModel):
    """What the commit step managed to write to DataHub, reported separately.

    Postgres is already committed by the time these writes run, so a catalog
    outage is not an import failure — `status: "failed"` here means the rows
    landed but the metadata did not, which is a different thing to fix.

    `lineage_edges` counts the column-level edges that landed; they hang off the
    generated transform's process entity now, so they come from `codegen`.
    """

    status: str
    raw_dataset_urn: str | None = None
    document_urn: str | None = None
    lineage_edges: int = 0
    lineage_targets: list[str] = Field(default_factory=list)
    codegen: CodegenSummary | None = None
    error: str | None = None


class CommitResponse(BaseModel):
    """Step 3 result — drives the wizard's success banner."""

    job_guid: uuid.UUID
    imported: int
    skipped: int
    products_created: int
    products_updated: int
    putaway_tasks_created: int
    datahub: DataHubPublishSummary | None = None


# ---------------------------------------------------------------------------
# Data Engineer Agent — mapping proposal (agent_specifications.md §2)
# ---------------------------------------------------------------------------


class ProposedColumnMapping(BaseModel):
    raw_column: str
    canonical_field: str
    confidence: float
    rationale: str = ""


class UnmatchedColumn(BaseModel):
    raw_column: str
    reason: str = ""


class AgentToolCall(BaseModel):
    """One read-only DataHub tool call the agent made while reasoning.

    Surfaced rather than only logged so the wizard can show *why* a proposal looks
    the way it does — in particular, that the search for prior uploads is what
    informed it.
    """

    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    result_preview: str = ""


class MappingProposalResponse(BaseModel):
    """The Data Engineer Agent's proposal. Nothing here has been persisted.

    `mapping` is the proposal in the exact shape `POST /{guid}/validate` accepts,
    so the wizard can pre-fill its dropdowns and a human can correct them before
    anything is written.
    """

    job_guid: uuid.UUID
    mapping: dict[str, str | None]
    mappings: list[ProposedColumnMapping]
    unmatched_columns: list[UnmatchedColumn]
    prior_mapping_note: str | None = None
    prior_raw_upload_urns: list[str] = Field(default_factory=list)
    overall_confidence: float | None = None
    narrative: str = ""
    tool_calls: list[AgentToolCall] = Field(default_factory=list)
