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

export interface CommitResponse {
  job_guid: string;
  imported: number;
  skipped: number;
  products_created: number;
  products_updated: number;
  putaway_tasks_created: number;
}
