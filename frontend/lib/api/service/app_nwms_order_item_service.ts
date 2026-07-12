import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  OrderItemCreate,
  OrderItemUpdate,
  OrderItemResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/order-items`;

export const orderItemService = {
  list(params?: { order_guid?: string; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.order_guid) q.set("order_guid", params.order_guid);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<OrderItemResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<OrderItemResponse>(`${BASE}/${guid}`);
  },

  create(payload: OrderItemCreate) {
    return apiFetch<OrderItemResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: OrderItemUpdate) {
    return apiFetch<OrderItemResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
