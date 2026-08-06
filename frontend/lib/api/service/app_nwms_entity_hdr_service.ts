import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  EntityHdrCreate,
  EntityHdrUpdate,
  EntityHdrResponse,
  EntityType,
} from "@/lib/api/model";

// The router mounts suppliers and buyers together under one generic prefix.
const BASE = `${API_MDA_PREFIX}/entities`;

export const entityHdrService = {
  list(params?: { entity_type?: EntityType; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.entity_type) q.set("entity_type", params.entity_type);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<EntityHdrResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<EntityHdrResponse>(`${BASE}/${guid}`);
  },

  create(payload: EntityHdrCreate) {
    return apiFetch<EntityHdrResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: EntityHdrUpdate) {
    return apiFetch<EntityHdrResponse>(`${BASE}/${guid}`, {
      method: "PATCH",
      body: payload,
    });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
