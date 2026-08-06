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

/**
 * A task pre-joined with the display fields the reslot board needs.
 *
 * Both location codes are non-optional, unlike a putaway task's suggested /
 * confirmed pair: a shuffle task's from/to are NOT NULL by the time the row
 * exists, so these are inner joins that can't come back empty.
 */
export interface ShuffleTaskBoardItem extends ShuffleTaskResponse {
  product_sku: string;
  product_name: string;
  from_location_code: string;
  to_location_code: string;
}

export interface ShuffleStatusCounts {
  total: number;
  /** pending + in-progress — still actionable. */
  open: number;
  completed: number;
  cancelled: number;
}

export interface ShuffleTaskBoardResponse {
  items: ShuffleTaskBoardItem[];
  total: number;
  /**
   * True facets: the `status` filter narrows `items` and `total`, but never
   * these, so filtering to one status doesn't zero out the other three.
   */
  counts: ShuffleStatusCounts;
}
