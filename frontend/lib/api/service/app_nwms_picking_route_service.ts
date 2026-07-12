import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  PickingRouteCreate,
  PickingRouteUpdate,
  PickingRouteResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/picking-routes`;

export const pickingRouteService = {
  list(params?: { order_guid?: string; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.order_guid) q.set("order_guid", params.order_guid);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<PickingRouteResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<PickingRouteResponse>(`${BASE}/${guid}`);
  },

  create(payload: PickingRouteCreate) {
    return apiFetch<PickingRouteResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: PickingRouteUpdate) {
    return apiFetch<PickingRouteResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
