import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  PickingStepCreate,
  PickingStepUpdate,
  PickingStepResponse,
  PickingStepMarkPickedRequest,
  PickingStepMarkPickedResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/picking-steps`;

export const pickingStepService = {
  list(params?: { route_guid?: string; skip?: number; limit?: number }) {
    const q = new URLSearchParams();
    if (params?.route_guid) q.set("route_guid", params.route_guid);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<PickingStepResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<PickingStepResponse>(`${BASE}/${guid}`);
  },

  create(payload: PickingStepCreate) {
    return apiFetch<PickingStepResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: PickingStepUpdate) {
    return apiFetch<PickingStepResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },

  markPicked(guid: string, payload: PickingStepMarkPickedRequest) {
    return apiFetch<PickingStepMarkPickedResponse>(`${BASE}/${guid}/mark-picked`, {
      method: "POST",
      body: payload,
    });
  },
};
