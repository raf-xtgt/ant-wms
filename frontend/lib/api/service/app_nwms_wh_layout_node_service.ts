import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  WhLayoutNodeCreate,
  WhLayoutNodeUpdate,
  WhLayoutNodeResponse,
  WhLayoutNodeSync,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/wh-layout-nodes`;

export const whLayoutNodeService = {
  list(params?: { floor_guid?: string; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.floor_guid) q.set("floor_guid", params.floor_guid);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<WhLayoutNodeResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<WhLayoutNodeResponse>(`${BASE}/${guid}`);
  },

  create(payload: WhLayoutNodeCreate) {
    return apiFetch<WhLayoutNodeResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: WhLayoutNodeUpdate) {
    return apiFetch<WhLayoutNodeResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },

  sync(payload: WhLayoutNodeSync) {
    return apiFetch<WhLayoutNodeResponse[]>(`${BASE}/sync`, { method: "POST", body: payload });
  },
};
