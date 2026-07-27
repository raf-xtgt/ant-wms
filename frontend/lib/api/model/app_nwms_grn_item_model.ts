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
