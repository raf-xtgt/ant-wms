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
  status: string;
  mapping_json: Record<string, unknown> | null;
  validation_findings: Record<string, unknown> | null;
  generated_script_path: string | null;
  process_urn: string | null;
  created_date: string;
}
