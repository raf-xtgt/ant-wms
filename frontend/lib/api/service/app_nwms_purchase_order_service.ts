import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  PurchaseOrderCreate,
  PurchaseOrderUpdate,
  PurchaseOrderResponse,
  PurchaseOrderDocStatus,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/purchase-orders`;

export const purchaseOrderService = {
  list(params?: {
    status?: string;
    doc_status?: PurchaseOrderDocStatus;
    supplier_entity_guid?: string;
    warehouse_guid?: string;
    search?: string;
    skip?: number;
    limit?: number;
  }) {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.doc_status) q.set("doc_status", params.doc_status);
    if (params?.supplier_entity_guid)
      q.set("supplier_entity_guid", params.supplier_entity_guid);
    if (params?.warehouse_guid) q.set("warehouse_guid", params.warehouse_guid);
    if (params?.search) q.set("search", params.search);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<PurchaseOrderResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<PurchaseOrderResponse>(`${BASE}/${guid}`);
  },

  create(payload: PurchaseOrderCreate) {
    return apiFetch<PurchaseOrderResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: PurchaseOrderUpdate) {
    return apiFetch<PurchaseOrderResponse>(`${BASE}/${guid}`, {
      method: "PATCH",
      body: payload,
    });
  },

  // Moves the PO from DRAFT to FINAL, locking its line items. Unlike a GRN
  // finalize this creates no downstream rows — a PO is an expectation that goods
  // will arrive, not a record that they did. Throws on 409 if already finalized.
  finalize(guid: string) {
    return apiFetch<PurchaseOrderResponse>(`${BASE}/${guid}/finalize`, { method: "POST" });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
