import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch, apiFetchForm } from "@/lib/utils";
import type {
  DataImportJobCreate,
  DataImportJobUpdate,
  DataImportJobResponse,
  ColumnPreviewResponse,
  ValidationFindingsResponse,
  CommitResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/data-import-jobs`;

export const dataImportJobService = {
  list(params?: { status?: string; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<DataImportJobResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<DataImportJobResponse>(`${BASE}/${guid}`);
  },

  create(payload: DataImportJobCreate) {
    return apiFetch<DataImportJobResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: DataImportJobUpdate) {
    return apiFetch<DataImportJobResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },

  // -- Inventory upload wizard ---------------------------------------------

  upload(file: File, warehouseGuid: string, token?: string) {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("warehouse_guid", warehouseGuid);
    return apiFetchForm<ColumnPreviewResponse>(`${BASE}/upload`, formData, token);
  },

  validateMapping(jobGuid: string, mapping: Record<string, string | null>) {
    return apiFetch<ValidationFindingsResponse>(`${BASE}/${jobGuid}/validate`, {
      method: "POST",
      body: { mapping },
    });
  },

  commit(jobGuid: string) {
    return apiFetch<CommitResponse>(`${BASE}/${jobGuid}/commit`, { method: "POST" });
  },
};
