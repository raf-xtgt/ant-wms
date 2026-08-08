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

/** A task pre-joined with the display fields the putaway board needs. */
export interface PutawayTaskBoardItem extends PutawayTaskResponse {
  product_sku: string;
  product_name: string;
  suggested_location_code: string | null;
  confirmed_location_code: string | null;
}

export interface PutawayStatusCounts {
  total: number;
  unallocated: number;
  pending_placement: number;
  placed: number;
}

export interface PutawayTaskBoardResponse {
  items: PutawayTaskBoardItem[];
  total: number;
  counts: PutawayStatusCounts;
}

// ---------------------------------------------------------------------------
// Putaway Planner Agent — location suggestion
// ---------------------------------------------------------------------------

/**
 * What the agent chose, and why. The call persists `suggested_location_guid`,
 * `ai_confidence` and `ai_allocation_rationale` onto the task and leaves its
 * status at "pending", so it belongs in the human's assign checkpoint rather
 * than replacing it.
 */
export interface SuggestLocationResponse {
  guid: string;
  suggested_location_guid: string;
  suggested_location_code: string | null;
  /**
   * A percentage, 0–100 — NOT the 0–1 scale the mapping agent uses. The backend
   * stores `confidence * 100`, so compare against a 0–1 threshold as
   * `ai_confidence / 100`.
   */
  ai_confidence: number;
  /** Already prose covering pick-path cost, demand bias and consolidation. */
  ai_allocation_rationale: string;
  pick_path_cost: number;
  demand_tag: string | null;
  consolidation: boolean;
  candidates_evaluated: number;
}

/**
 * The batch run of the same agent over every pending, unsuggested task —
 * auto-fired by the upload wizards right after commit.
 */
export interface SuggestPendingLocationsResponse {
  /**
   * Tasks this call actually attempted. Capped server-side, so it is not
   * necessarily the tenant's whole pending backlog — anything past the cap stays
   * pending and can still be planned one at a time from the Putaway board.
   */
  processed: number;
  suggested: SuggestLocationResponse[];
  /** Tasks the agent couldn't plan. Never a request failure — one bad task
   * doesn't abort the batch. */
  failed: { task_guid: string; error: string }[];
}
