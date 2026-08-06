/** The Market Trend Analyst's tag vocabulary — the backend 422s on anything else. */
export type DemandClassification = "stable-demand" | "trending-up" | "declining-demand";

export interface ProductCreate {
  sku: string;
  name: string;
  description?: string | null;
  unit_cost?: number;
  category?: string | null;
  reorder_point?: number;
}

export interface ProductUpdate {
  name?: string;
  description?: string | null;
  unit_cost?: number;
  category?: string | null;
  reorder_point?: number;
  demand_classification?: "stable-demand" | "trending-up" | "declining-demand";
  demand_rationale?: string | null;
}

export interface ProductResponse {
  guid: string;
  tenant_guid: string;
  sku: string;
  name: string;
  description: string | null;
  unit_cost: number;
  category: string | null;
  reorder_point: number;
  demand_classification: string;
  demand_rationale: string | null;
  last_analysis_date: string | null;
  created_date: string;
  quantity_on_hand: number;
  quantity_unassigned: number;
}
