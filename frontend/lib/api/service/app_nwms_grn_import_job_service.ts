import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch, apiFetchForm } from "@/lib/utils";
import type {
  GrnImportJobResponse,
  GrnColumnPreviewResponse,
  GrnValidationFindingsResponse,
  GrnCommitResponse,
  GrnUnknownSkuResolutions,
  GrnMappingProposalResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/grn-import-jobs`;

export const grnImportJobService = {
  list(params?: { status?: string; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<GrnImportJobResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<GrnImportJobResponse>(`${BASE}/${guid}`);
  },

  // -- GRN upload wizard ----------------------------------------------------

  // A `poNumber` marks the file as a receipt against that purchase order, which
  // is what makes commit gate its lines on the 2-way match. A number that does
  // not resolve is a 409 with nothing created — never a silently unlinked upload.
  upload(file: File, warehouseGuid: string, poNumber?: string, token?: string) {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("warehouse_guid", warehouseGuid);
    if (poNumber) formData.append("po_number", poNumber);
    return apiFetchForm<GrnColumnPreviewResponse>(`${BASE}/upload`, formData, token);
  },

  // Asks the Data Engineer Agent to read the uploaded columns. Takes no body —
  // the job already knows the file. Slow (an LLM round trip) and best-effort:
  // the wizard still works manually if this fails. A PO-linked job comes back
  // with no unknown-SKU proposals; that judgement is the match's to make.
  proposeMapping(jobGuid: string) {
    return apiFetch<GrnMappingProposalResponse>(`${BASE}/${jobGuid}/propose-mapping`, {
      method: "POST",
    });
  },

  validateMapping(jobGuid: string, mapping: Record<string, string | null>) {
    return apiFetch<GrnValidationFindingsResponse>(`${BASE}/${jobGuid}/validate`, {
      method: "POST",
      body: { mapping },
    });
  },

  // Commits the file as one already-finalized GRN. Rows missing from
  // `unknownSkuResolutions` are skipped rather than creating a product.
  commit(jobGuid: string, unknownSkuResolutions: GrnUnknownSkuResolutions = {}) {
    return apiFetch<GrnCommitResponse>(`${BASE}/${jobGuid}/commit`, {
      method: "POST",
      body: { unknown_sku_resolutions: unknownSkuResolutions },
    });
  },
};
