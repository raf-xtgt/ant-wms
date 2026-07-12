import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  WarehouseCreate,
  WarehouseUpdate,
  WarehouseResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/warehouses`;

export const warehouseService = {
  list(params?: { skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<WarehouseResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<WarehouseResponse>(`${BASE}/${guid}`);
  },

  create(payload: WarehouseCreate) {
    return apiFetch<WarehouseResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: WarehouseUpdate) {
    return apiFetch<WarehouseResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
