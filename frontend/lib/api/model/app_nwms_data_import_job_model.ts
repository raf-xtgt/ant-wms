export interface DataImportJobCreate {
  filename: string;
  uploaded_by?: string | null;
  raw_dataset_urn?: string | null;
}

export interface DataImportJobUpdate {
  status?: "uploaded" | "mapping" | "validating" | "confirmed" | "completed" | "failed";
  mapping_json?: Record<string, unknown> | null;
  validation_findings?: Record<string, unknown> | null;
  generated_script_path?: string | null;
  process_urn?: string | null;
  raw_dataset_urn?: string | null;
}

export interface DataImportJobResponse {
  guid: string;
  tenant_guid: string;
  uploaded_by: string | null;
  filename: string;
  raw_dataset_urn: string | null;
  storage_path: string | null;
  warehouse_guid: string | null;
  status: string;
  mapping_json: Record<string, unknown> | null;
  validation_findings: Record<string, unknown> | null;
  generated_script_path: string | null;
  process_urn: string | null;
  created_date: string;
}

// ---------------------------------------------------------------------------
// Inventory upload wizard
// ---------------------------------------------------------------------------

export const CANONICAL_FIELDS = [
  "sku", "name", "description", "category", "unit_cost", "reorder_point", "quantity_on_hand",
] as const;
export type CanonicalField = typeof CANONICAL_FIELDS[number];
export const REQUIRED_CANONICAL_FIELDS: CanonicalField[] = ["sku", "name"];

export interface ColumnPreviewResponse {
  job_guid: string;
  filename: string;
  storage_path: string;
  headers: string[];
  sample_rows: string[][];
}

export interface MappingRequest {
  mapping: Record<string, CanonicalField | null>;
}

export interface ValidationIssue {
  row: number;
  issue: string;
  severity: "error" | "warning";
}

export interface ValidationFindingsResponse {
  job_guid: string;
  total_rows: number;
  valid_rows: number;
  invalid_rows: number;
  warning_rows: number;
  issues: ValidationIssue[];
  issues_truncated: boolean;
}

export interface CodegenSummary {
  status: string;
  script_path: string | null;
  process_urn: string | null;
  flow_urn: string | null;
  lineage_edges: number;
  lineage_targets: string[];
  error?: string | null;
}

/**
 * The catalog half of a commit. Shared by the GRN commit response, which emits
 * the same shape minus `codegen`.
 *
 * `codegen` and `error` are both optional and nullable: the inventory response
 * is a Pydantic model, so it always sends them (as null when unset), while the
 * GRN response is a raw dict that omits the keys entirely.
 */
export interface DataHubPublishSummary {
  status: string;
  raw_dataset_urn: string | null;
  document_urn: string | null;
  lineage_edges: number;
  lineage_targets: string[];
  codegen?: CodegenSummary | null;
  error?: string | null;
}

export interface CommitResponse {
  job_guid: string;
  imported: number;
  skipped: number;
  products_created: number;
  products_updated: number;
  putaway_tasks_created: number;
  /** Best-effort catalog write; a `status: "failed"` here does not undo the import. */
  datahub: DataHubPublishSummary | null;
}

// ---------------------------------------------------------------------------
// Data Engineer Agent — mapping proposal
// ---------------------------------------------------------------------------

export interface ProposedColumnMapping {
  raw_column: string;
  canonical_field: string;
  confidence: number;
  rationale: string;
}

/** A column the agent could not place. It still gets a row in the wizard, mapped to null. */
export interface UnmatchedColumn {
  raw_column: string;
  reason: string;
}

export interface AgentToolCall {
  tool: string;
  args: Record<string, unknown>;
  result_preview: string;
}

export interface MappingProposalResponse {
  job_guid: string;
  /** Already in the shape `/validate` accepts — seed the wizard straight from this. */
  mapping: Record<string, string | null>;
  mappings: ProposedColumnMapping[];
  unmatched_columns: UnmatchedColumn[];
  /** Non-null means the agent recognised this file's shape from an earlier upload. */
  prior_mapping_note: string | null;
  prior_raw_upload_urns: string[];
  overall_confidence: number | null;
  narrative: string;
  tool_calls: AgentToolCall[];
}
