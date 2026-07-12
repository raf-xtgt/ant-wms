import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  OrderCreate,
  OrderUpdate,
  OrderResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/orders`;

export const orderService = {
  list(params?: { status?: string; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<OrderResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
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
};
