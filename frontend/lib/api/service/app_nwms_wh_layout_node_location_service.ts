import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  WhLayoutNodeLocationCreate,
  WhLayoutNodeLocationUpdate,
  WhLayoutNodeLocationResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/wh-layout-node-locations`;

export const whLayoutNodeLocationService = {
  list(params?: {
    layout_node_guid?: string;
    warehouse_guid?: string;
    floor_guid?: string;
    search?: string;
    status?: "active" | "inactive";
    skip?: number;
    limit?: number;
  }) {
    const q = new URLSearchParams();
    if (params?.layout_node_guid) q.set("layout_node_guid", params.layout_node_guid);
    if (params?.warehouse_guid) q.set("warehouse_guid", params.warehouse_guid);
    if (params?.floor_guid) q.set("floor_guid", params.floor_guid);
    if (params?.search) q.set("search", params.search);
    if (params?.status) q.set("status", params.status);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<WhLayoutNodeLocationResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<WhLayoutNodeLocationResponse>(`${BASE}/${guid}`);
  },

  create(payload: WhLayoutNodeLocationCreate) {
    return apiFetch<WhLayoutNodeLocationResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: WhLayoutNodeLocationUpdate) {
    return apiFetch<WhLayoutNodeLocationResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
