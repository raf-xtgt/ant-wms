import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  WhFloorCreate,
  WhFloorUpdate,
  WhFloorResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/wh-floors`;

export const whFloorService = {
  list(params?: { wh_guid?: string; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.wh_guid) q.set("wh_guid", params.wh_guid);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<WhFloorResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<WhFloorResponse>(`${BASE}/${guid}`);
  },

  create(payload: WhFloorCreate) {
    return apiFetch<WhFloorResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: WhFloorUpdate) {
    return apiFetch<WhFloorResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
