export interface PutawayTaskCreate {
  warehouse_guid: string;
  product_guid: string;
  source: "inventory_upload" | "grn_item";
  quantity: number;
  batch_guid?: string | null;
  source_guid?: string | null;
  inventory_guid?: string | null;
  suggested_location_guid?: string | null;
  confirmed_location_guid?: string | null;
  ai_confidence?: number | null;
  ai_allocation_rationale?: string | null;
  assigned_user_guid?: string | null;
}

export interface PutawayTaskUpdate {
  status?: "pending" | "allocated" | "stored" | "completed";
  suggested_location_guid?: string | null;
  confirmed_location_guid?: string | null;
  ai_confidence?: number | null;
  ai_allocation_rationale?: string | null;
  assigned_user_guid?: string | null;
}

export interface PutawayTaskResponse {
  guid: string;
  tenant_guid: string;
  warehouse_guid: string;
  product_guid: string;
  batch_guid: string | null;
  source: "inventory_upload" | "grn_item";
  source_guid: string | null;
  source_label: string | null;
  inventory_guid: string | null;
  quantity: number;
  suggested_location_guid: string | null;
  confirmed_location_guid: string | null;
  ai_confidence: number | null;
  ai_allocation_rationale: string | null;
  status: "pending" | "allocated" | "stored" | "completed";
  assigned_user_guid: string | null;
  created_date: string;
  updated_date: string;
}

export interface ConfirmPlacementRequest {
  location_guid?: string | null;
}
