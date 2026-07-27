import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  GrnCreate,
  GrnUpdate,
  GrnResponse,
  GrnDocStatus,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/grns`;

export const grnService = {
  list(params?: {
    status?: string;
    doc_status?: GrnDocStatus;
    warehouse_guid?: string;
    search?: string;
    skip?: number;
    limit?: number;
  }) {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.doc_status) q.set("doc_status", params.doc_status);
    if (params?.warehouse_guid) q.set("warehouse_guid", params.warehouse_guid);
    if (params?.search) q.set("search", params.search);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<GrnResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<GrnResponse>(`${BASE}/${guid}`);
  },

  create(payload: GrnCreate) {
    return apiFetch<GrnResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: GrnUpdate) {
    return apiFetch<GrnResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  // Moves the GRN from DRAFT to FINAL, generating its inventory and putaway
  // tasks. Throws on 409 if it was already finalized.
  finalize(guid: string) {
    return apiFetch<GrnResponse>(`${BASE}/${guid}/finalize`, { method: "POST" });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
