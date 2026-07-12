import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  ShuffleTaskCreate,
  ShuffleTaskUpdate,
  ShuffleTaskResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/shuffle-tasks`;

export const shuffleTaskService = {
  list(params?: { warehouse_guid?: string; status?: string; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.warehouse_guid) q.set("warehouse_guid", params.warehouse_guid);
    if (params?.status) q.set("status", params.status);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<ShuffleTaskResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<ShuffleTaskResponse>(`${BASE}/${guid}`);
  },

  create(payload: ShuffleTaskCreate) {
    return apiFetch<ShuffleTaskResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: ShuffleTaskUpdate) {
    return apiFetch<ShuffleTaskResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },
};
