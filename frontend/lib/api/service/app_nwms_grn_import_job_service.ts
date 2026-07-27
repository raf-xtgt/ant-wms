import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch, apiFetchForm } from "@/lib/utils";
import type {
  GrnImportJobResponse,
  GrnColumnPreviewResponse,
  GrnValidationFindingsResponse,
  GrnCommitResponse,
  GrnUnknownSkuResolutions,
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

  upload(file: File, warehouseGuid: string, token?: string) {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("warehouse_guid", warehouseGuid);
    return apiFetchForm<GrnColumnPreviewResponse>(`${BASE}/upload`, formData, token);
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
