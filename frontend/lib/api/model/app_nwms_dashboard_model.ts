/** The four agents, keyed by a stable id rather than their display name. */
export type AgentKey =
  | "data_engineer"
  | "putaway_planner"
  | "market_trend_analyst"
  | "warehouse_optimization";

export interface DashboardInventoryHealth {
  total_skus: number;
  /** Products whose total on-hand is below their reorder point, zero-stock ones included. */
  low_stock_count: number;
}

/** Cancelled orders are absent by design — they never moved through the funnel. */
export interface DashboardOrderFunnel {
  pending: number;
  picking: number;
  packed: number;
  shipped: number;
}

export interface DashboardAgentSnapshot {
  key: AgentKey;
  name: string;
  /** Null for an agent that has never produced anything — renders as "never". */
  last_active: string | null;
  headline: string;
}

export interface DashboardSummaryResponse {
  inventory_health: DashboardInventoryHealth;
  order_funnel: DashboardOrderFunnel;
  agents: DashboardAgentSnapshot[];
  inventory_value: number;
}
