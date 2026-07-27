export interface GrnImportJobResponse {
  guid: string;
  tenant_guid: string;
  uploaded_by: string | null;
  warehouse_guid: string;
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

export interface GrnCommitResponse {
  job_guid: string;
  grn_guid: string;
  grn_number: string;
  items_created: number;
  products_created: number;
  skipped_count: number;
}
