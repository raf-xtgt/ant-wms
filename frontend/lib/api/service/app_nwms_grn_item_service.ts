import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  GrnItemCreate,
  GrnItemUpdate,
  GrnItemResponse,
  GrnItemListResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/grn-items`;

export const grnItemService = {
  list(params?: { grn_guid?: string; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.grn_guid) q.set("grn_guid", params.grn_guid);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<GrnItemListResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<GrnItemResponse>(`${BASE}/${guid}`);
  },

  create(payload: GrnItemCreate) {
    return apiFetch<GrnItemResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: GrnItemUpdate) {
    return apiFetch<GrnItemResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
