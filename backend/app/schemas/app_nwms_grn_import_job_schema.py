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
    po_guid: uuid.UUID | None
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
    # Echoed back so the wizard can show, from step 1 onwards, that this upload is
    # a receipt against a PO — and therefore that commit will gate its lines on the
    # 2-way match rather than receiving everything in the file.
    po_guid: uuid.UUID | None = None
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


class MatchSummary(BaseModel):
    """The 2-way match's three-outcome split for a PO-linked upload.

    Only the counts, never the lines: the wizard's success banner needs to say
    "3 matched, 1 variance, 1 exception held back" without a second round-trip,
    and anything more detailed belongs on the GRN itself.
    """

    matched_count: int
    variance_count: int
    exception_count: int
    po_status: str


class CommitResponse(BaseModel):
    """Step 3 result — drives the wizard's success banner."""

    job_guid: uuid.UUID
    grn_guid: uuid.UUID
    grn_number: str
    items_created: int
    products_created: int
    skipped_count: int
    # None when the upload had no linked PO — no match ran, so there is no split
    # to report, which is different from a match that found nothing.
    match_summary: MatchSummary | None = None
    datahub: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# GRN Data Engineer Agent — mapping proposal (agent_specifications.md §2)
# ---------------------------------------------------------------------------


class ProposedColumnMapping(BaseModel):
    raw_column: str
    canonical_field: str
    confidence: float
    rationale: str = ""


class ProposedUnmatchedColumn(BaseModel):
    raw_column: str
    reason: str = ""


class UnknownSkuProposal(BaseModel):
    """The agent's recommended answer to one unknown-SKU question.

    Keyed by SKU rather than by row because the SKU is the durable identity — the
    same unknown SKU can appear on several rows, and the row numbers only become
    exact once `/validate` has streamed the whole file. `rows` carries whichever
    row numbers are known at proposal time, and `action` is one of the two the
    real `CommitRequest` contract accepts. There is deliberately no third option:
    the wizard cannot map an unknown SKU onto an existing product, so proposing
    that would be advice nothing can act on.
    """

    sku: str
    action: Literal["create", "skip"]
    rationale: str = ""
    rows: list[int] = Field(default_factory=list)


class AgentToolCall(BaseModel):
    """One read-only DataHub tool call the agent made while reasoning."""

    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    result_preview: str = ""


class GrnMappingProposalResponse(BaseModel):
    """The GRN Data Engineer Agent's proposal. Nothing here has been persisted.

    `mapping` is the proposal in the exact shape `POST /{guid}/validate` accepts,
    and `unknown_sku_resolutions` is in the exact shape `POST /{guid}/commit`
    accepts, so the wizard pre-fills both steps and a human confirms or corrects
    them before anything is written.
    """

    job_guid: uuid.UUID
    mapping: dict[str, str | None]
    mappings: list[ProposedColumnMapping]
    unmatched_columns: list[ProposedUnmatchedColumn]
    # Empty whenever the job has a linked PO: matching answers the unknown-SKU
    # question deterministically there (an unmatched SKU is a receiving
    # exception), so a proposal would be output nobody reads.
    unknown_sku_proposals: list[UnknownSkuProposal] = Field(default_factory=list)
    unknown_sku_resolutions: dict[int, Literal["create", "skip"]] = Field(
        default_factory=dict
    )
    po_guid: uuid.UUID | None = None
    prior_mapping_note: str | None = None
    prior_raw_upload_urns: list[str] = Field(default_factory=list)
    overall_confidence: float | None = None
    narrative: str = ""
    tool_calls: list[AgentToolCall] = Field(default_factory=list)
