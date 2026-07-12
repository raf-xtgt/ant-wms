import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  InventoryCreate,
  InventoryUpdate,
  InventoryResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/inventory`;

export const inventoryService = {
  list(params?: { product_guid?: string; location_guid?: string; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.product_guid) q.set("product_guid", params.product_guid);
    if (params?.location_guid) q.set("location_guid", params.location_guid);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<InventoryResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<InventoryResponse>(`${BASE}/${guid}`);
  },

  create(payload: InventoryCreate) {
    return apiFetch<InventoryResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: InventoryUpdate) {
    return apiFetch<InventoryResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
