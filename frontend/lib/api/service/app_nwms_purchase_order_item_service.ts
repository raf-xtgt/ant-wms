import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  PurchaseOrderItemCreate,
  PurchaseOrderItemUpdate,
  PurchaseOrderItemResponse,
  PurchaseOrderItemListResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/purchase-order-items`;

export const purchaseOrderItemService = {
  list(params?: { po_guid?: string; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.po_guid) q.set("po_guid", params.po_guid);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<PurchaseOrderItemListResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<PurchaseOrderItemResponse>(`${BASE}/${guid}`);
  },

  create(payload: PurchaseOrderItemCreate) {
    return apiFetch<PurchaseOrderItemResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: PurchaseOrderItemUpdate) {
    return apiFetch<PurchaseOrderItemResponse>(`${BASE}/${guid}`, {
      method: "PATCH",
      body: payload,
    });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
