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
