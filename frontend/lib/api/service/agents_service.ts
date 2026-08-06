import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  MarketTrendCycleResponse,
  WarehouseOptimizationCycleResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/agents`;

/**
 * On-demand agent cycle triggers.
 *
 * Unlike the other agent endpoints — which hang off the resource they act on,
 * e.g. `putawayTaskService.suggestLocation()` — these two run a sweep across
 * every eligible SKU rather than answering a question about one row, so they
 * get their own service.
 *
 * Both are slow (a DataHub trust gate followed by LLM calls) and both write to
 * DataHub as a side effect. Neither is idempotent.
 */
export const agentsService = {
  /** `limit` overrides MAX_PRODUCTS_PER_CYCLE; the backend caps it at 500. */
  runMarketTrendAnalyst(limit?: number) {
    const qs = limit !== undefined ? `?limit=${limit}` : "";
    return apiFetch<MarketTrendCycleResponse>(`${BASE}/market-trend-analyst/run${qs}`, {
      method: "POST",
    });
  },

  runWarehouseOptimization(limit?: number) {
    const qs = limit !== undefined ? `?limit=${limit}` : "";
    return apiFetch<WarehouseOptimizationCycleResponse>(
      `${BASE}/warehouse-optimization/run${qs}`,
      { method: "POST" }
    );
  },
};
