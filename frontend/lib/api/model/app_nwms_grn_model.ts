export type GrnDocStatus = "DRAFT" | "FINAL";

export interface GrnCreate {
  // No grn_number — the backend assigns it ("GRN-10000" upwards, per tenant).
  warehouse_guid: string;
  uploaded_by?: string | null;
  // Optional: linking a PO switches finalize onto the 2-way matching path.
  // Omitting it keeps the off-PO / ad hoc receipt behaviour.
  po_guid?: string | null;
}

export interface GrnUpdate {
  // No doc_status — it only moves via grnService.finalize().
  status?: "uploaded" | "processing" | "completed" | "cancelled";
  warehouse_guid?: string;
  po_guid?: string | null;
}

export interface GrnResponse {
  guid: string;
  tenant_guid: string;
  grn_number: string;
  uploaded_by: string | null;
  warehouse_guid: string | null;
  /** Null for an off-PO / ad hoc receipt; set once at creation, never changed. */
  po_guid: string | null;
  status: string;
  doc_status: GrnDocStatus;
  created_date: string;
  item_count: number;
}
