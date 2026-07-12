import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  InventoryBatchCreate,
  InventoryBatchUpdate,
  InventoryBatchResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/inventory-batches`;

export const inventoryBatchService = {
  list(params?: { product_guid?: string; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.product_guid) q.set("product_guid", params.product_guid);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<InventoryBatchResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<InventoryBatchResponse>(`${BASE}/${guid}`);
  },

  create(payload: InventoryBatchCreate) {
    return apiFetch<InventoryBatchResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: InventoryBatchUpdate) {
    return apiFetch<InventoryBatchResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
