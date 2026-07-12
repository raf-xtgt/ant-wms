export interface GrnCreate {
  grn_number: string;
  uploaded_by?: string | null;
}

export interface GrnUpdate {
  status?: "uploaded" | "processing" | "completed" | "cancelled";
}

export interface GrnResponse {
  guid: string;
  tenant_guid: string;
  grn_number: string;
  uploaded_by: string | null;
  status: string;
  created_date: string;
}
