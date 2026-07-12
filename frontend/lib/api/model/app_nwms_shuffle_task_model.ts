export interface ShuffleTaskCreate {
  warehouse_guid: string;
  product_guid: string;
  from_location_guid: string;
  to_location_guid: string;
  quantity: number;
  batch_guid?: string | null;
  reason?: string | null;
  priority?: "low" | "medium" | "high" | "critical";
  assigned_user_guid?: string | null;
}

export interface ShuffleTaskUpdate {
  status?: "pending" | "in-progress" | "completed" | "cancelled";
  priority?: "low" | "medium" | "high" | "critical";
  assigned_user_guid?: string | null;
  reason?: string | null;
}

export interface ShuffleTaskResponse {
  guid: string;
  tenant_guid: string;
  warehouse_guid: string;
  product_guid: string;
  batch_guid: string | null;
  from_location_guid: string;
  to_location_guid: string;
  quantity: number;
  reason: string | null;
  priority: string;
  status: string;
  assigned_user_guid: string | null;
  created_date: string;
  updated_date: string;
}
