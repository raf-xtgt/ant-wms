export interface OrderCreate {
  warehouse_guid: string;
  channel?: string | null;
  order_date?: string | null;
}

export interface OrderUpdate {
  channel?: string | null;
  status?: "pending" | "picking" | "packed" | "shipped" | "cancelled";
}

export type OrderStatus = "pending" | "picking" | "packed" | "shipped" | "cancelled";

export interface OrderResponse {
  guid: string;
  tenant_guid: string;
  warehouse_guid: string;
  order_number: string;
  channel: string | null;
  status: string;
  order_date: string;
  created_date: string;
  /** Line count, resolved server-side for the list view. */
  item_count: number;
  /** Most recent picking route's generation_method, or null when none exists yet. */
  route_generation_method: "deterministic" | "agentic" | null;
}

export interface GeneratePickingRouteRequest {
  /** "agentic" is accepted by the schema but rejected by the backend with a 501 —
   *  no optimization agent is deployed yet. */
  generation_method?: "deterministic" | "agentic";
}

export interface OrderDiscrepancyItem {
  product_guid: string;
  product_sku: string;
  product_name: string;
  quantity_requested: number;
  quantity_picked: number;
  delta: number;
}

export interface OrderDiscrepancyReportResponse {
  has_shortages: boolean;
  items: OrderDiscrepancyItem[];
}
