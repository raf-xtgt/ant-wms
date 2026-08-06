import type { DataHubPublishSummary } from "./app_nwms_data_import_job_model";

export interface GrnImportJobResponse {
  guid: string;
  tenant_guid: string;
  uploaded_by: string | null;
  warehouse_guid: string;
  /** Set when the upload named a PO — commit then gates its lines on the 2-way match. */
  po_guid: string | null;
  grn_guid: string | null;
  filename: string;
  storage_path: string | null;
  status: string;
  mapping_json: Record<string, unknown> | null;
  validation_findings: Record<string, unknown> | null;
  created_date: string;
  updated_date: string;
}

// ---------------------------------------------------------------------------
// GRN upload wizard
// ---------------------------------------------------------------------------

export const GRN_CANONICAL_FIELDS = [
  "sku",
  "product_name",
  "batch_number",
  "expiration_date",
  "quantity_received",
  "location_code",
] as const;
export type GrnCanonicalField = (typeof GRN_CANONICAL_FIELDS)[number];
export const GRN_REQUIRED_CANONICAL_FIELDS: GrnCanonicalField[] = ["sku", "quantity_received"];

export interface GrnColumnPreviewResponse {
  job_guid: string;
  filename: string;
  storage_path: string;
  warehouse_guid: string;
  /** Resolved from the upload's `po_number`; null for an off-PO/ad-hoc receipt. */
  po_guid: string | null;
  headers: string[];
  sample_rows: string[][];
}

export interface GrnMappingRequest {
  mapping: Record<string, GrnCanonicalField | null>;
}

export interface GrnValidationIssue {
  row: number;
  issue: string;
  severity: "error" | "warning";
}

/** A syntactically fine SKU with no matching product — the user resolves it in step 3. */
export interface GrnUnknownSku {
  row: number;
  sku: string;
}

export interface GrnValidationFindingsResponse {
  job_guid: string;
  total_rows: number;
  valid_rows: number;
  invalid_rows: number;
  warning_rows: number;
  issues: GrnValidationIssue[];
  issues_truncated: boolean;
  unknown_skus: GrnUnknownSku[];
}

export type GrnUnknownSkuAction = "create" | "skip";

/** Row number → what to do about that row's unknown SKU. Omitted rows are skipped. */
export type GrnUnknownSkuResolutions = Record<number, GrnUnknownSkuAction>;

export interface GrnCommitRequest {
  unknown_sku_resolutions: GrnUnknownSkuResolutions;
}

/**
 * The 2-way match's three-outcome split. Only matched and quantity-variance
 * lines produced stock; a receiving exception is a SKU that was not on the
 * linked PO at all and is held back for a human.
 */
export interface GrnMatchSummary {
  matched_count: number;
  variance_count: number;
  exception_count: number;
  po_status: string;
}

export interface GrnCommitResponse {
  job_guid: string;
  grn_guid: string;
  grn_number: string;
  items_created: number;
  products_created: number;
  skipped_count: number;
  /** Null when no PO was linked — no match ran, which is not the same as a match that found nothing. */
  match_summary: GrnMatchSummary | null;
  /** Best-effort catalog write; a `status: "failed"` here does not undo the receipt. */
  datahub: DataHubPublishSummary | null;
}

// ---------------------------------------------------------------------------
// Data Engineer Agent — GRN mapping proposal
// ---------------------------------------------------------------------------

export interface GrnProposedColumnMapping {
  raw_column: string;
  canonical_field: string;
  confidence: number;
  rationale: string;
}

/** A column the agent could not place. It still gets a row in the wizard, mapped to null. */
export interface GrnProposedUnmatchedColumn {
  raw_column: string;
  reason: string;
}

/**
 * What the agent thinks should happen to one unknown SKU. Keyed by SKU rather
 * than row because one SKU can appear on several rows; `rows` are the file rows
 * carrying it, numbered the same way `/validate` numbers its `unknown_skus`.
 */
export interface UnknownSkuProposal {
  sku: string;
  action: GrnUnknownSkuAction;
  rationale: string;
  rows: number[];
}

export interface GrnAgentToolCall {
  tool: string;
  args: Record<string, unknown>;
  result_preview: string;
}

export interface GrnMappingProposalResponse {
  job_guid: string;
  /** Already in the shape `/validate` accepts — seed the wizard straight from this. */
  mapping: Record<string, string | null>;
  mappings: GrnProposedColumnMapping[];
  unmatched_columns: GrnProposedUnmatchedColumn[];
  /** Always empty when `po_guid` is set — matching resolves those deterministically instead. */
  unknown_sku_proposals: UnknownSkuProposal[];
  /**
   * The same recommendations pre-expanded into the `{row: action}` body `/commit`
   * takes. JSON stringifies those int keys, and the wizard keys off SKU so a
   * human re-mapping columns after this call can't desync it — prefer
   * `unknown_sku_proposals`.
   */
  unknown_sku_resolutions: Record<string, GrnUnknownSkuAction>;
  po_guid: string | null;
  /** Non-null means the agent recognised this file's shape from an earlier upload. */
  prior_mapping_note: string | null;
  prior_raw_upload_urns: string[];
  overall_confidence: number | null;
  narrative: string;
  tool_calls: GrnAgentToolCall[];
}
