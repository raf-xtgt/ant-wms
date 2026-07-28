import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  OrderCreate,
  OrderUpdate,
  OrderResponse,
  GeneratePickingRouteRequest,
  OrderDiscrepancyReportResponse,
  PickingRouteResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/orders`;

export const orderService = {
  list(params?: {
    search?: string;
    status?: string;
    channel?: string;
    skip?: number;
    limit?: number;
  }) {
    const q = new URLSearchParams();
    if (params?.search) q.set("search", params.search);
    if (params?.status) q.set("status", params.status);
    if (params?.channel) q.set("channel", params.channel);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<OrderResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  channels() {
    return apiFetch<string[]>(`${BASE}/channels`);
  },

  get(guid: string) {
    return apiFetch<OrderResponse>(`${BASE}/${guid}`);
  },

  create(payload: OrderCreate) {
    return apiFetch<OrderResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: OrderUpdate) {
    return apiFetch<OrderResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },

  generatePickingRoute(guid: string, payload?: GeneratePickingRouteRequest) {
    return apiFetch<PickingRouteResponse>(`${BASE}/${guid}/generate-picking-route`, {
      method: "POST",
      body: payload ?? {},
    });
  },

  getDiscrepancyReport(guid: string) {
    return apiFetch<OrderDiscrepancyReportResponse>(`${BASE}/${guid}/discrepancy-report`);
  },

  confirmPacking(guid: string) {
    return apiFetch<OrderResponse>(`${BASE}/${guid}/confirm-packing`, { method: "POST" });
  },

  markShipped(guid: string) {
    return apiFetch<OrderResponse>(`${BASE}/${guid}/mark-shipped`, { method: "POST" });
  },
};
