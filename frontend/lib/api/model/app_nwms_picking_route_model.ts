export interface PickingRouteCreate {
  order_guid: string;
  assigned_user_guid?: string | null;
  generation_method?: "deterministic" | "agentic";
  optimized_path_json?: Record<string, unknown> | null;
}

export interface PickingRouteUpdate {
  assigned_user_guid?: string | null;
  status?: "generated" | "in-progress" | "completed" | "cancelled";
  generation_method?: "deterministic" | "agentic";
  optimized_path_json?: Record<string, unknown> | null;
}

export interface PickingRouteResponse {
  guid: string;
  tenant_guid: string;
  order_guid: string;
  assigned_user_guid: string | null;
  status: string;
  generation_method: "deterministic" | "agentic";
  optimized_path_json: Record<string, unknown> | null;
  created_date: string;
}
