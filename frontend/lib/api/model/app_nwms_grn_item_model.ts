export interface GrnItemCreate {
  grn_guid: string;
  product_guid: string;
  quantity_received: number;
  batch_number?: string | null;
  expiration_date?: string | null;
  target_location_guid?: string | null;
  ai_confidence?: number | null;
  ai_allocation_rationale?: string | null;
}

export interface GrnItemUpdate {
  // No product_guid — a line's product is fixed once created; delete and re-add.
  quantity_received?: number;
  batch_number?: string | null;
  expiration_date?: string | null;
  quantity_stored?: number;
  target_location_guid?: string | null;
  ai_confidence?: number | null;
  ai_allocation_rationale?: string | null;
}

/**
 * The three outcomes a GRN line can have against its linked PO. Deterministic
 * arithmetic, not an agent output — which is why it renders live rather than
 * staying hidden like the `ai_*` fields.
 */
export type GrnMatchStatus = "matched" | "quantity_variance" | "receiving_exception";

export interface GrnItemResponse {
  guid: string;
  tenant_guid: string;
  grn_guid: string;
  product_guid: string;
  batch_number: string | null;
  expiration_date: string | null;
  quantity_received: number;
  quantity_stored: number;
  target_location_guid: string | null;
  ai_confidence: number | null;
  ai_allocation_rationale: string | null;
  // Both populated only when the parent GRN has a linked PO; null otherwise.
  matched_po_item_guid: string | null;
  match_status: GrnMatchStatus | null;
  created_date: string;
}

/**
 * What `GET /grn-items` returns — the plain row plus the joined display fields
 * the detail table renders. Create/update/get still return `GrnItemResponse`.
 */
export interface GrnItemListResponse extends GrnItemResponse {
  product_sku: string;
  product_name: string;
  location_code: string | null;
}
