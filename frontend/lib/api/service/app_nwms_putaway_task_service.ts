import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  PutawayTaskBoardResponse,
  PutawayTaskCreate,
  PutawayTaskUpdate,
  PutawayTaskResponse,
  SuggestLocationResponse,
  SuggestPendingLocationsResponse,
} from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/putaway-tasks`;

export const putawayTaskService = {
  list(params?: {
    warehouse_guid?: string;
    status?: string;
    source?: string;
    skip?: number;
    limit?: number;
  }) {
    const q = new URLSearchParams();
    if (params?.warehouse_guid) q.set("warehouse_guid", params.warehouse_guid);
    if (params?.status) q.set("status", params.status);
    if (params?.source) q.set("source", params.source);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<PutawayTaskResponse[]>(`${BASE}${qs ? `?${qs}` : ""}`);
  },

  getBoard(params?: {
    warehouse_guid?: string;
    source?: string;
    search?: string;
    skip?: number;
    limit?: number;
  }) {
    const q = new URLSearchParams();
    if (params?.warehouse_guid) q.set("warehouse_guid", params.warehouse_guid);
    if (params?.source) q.set("source", params.source);
    if (params?.search) q.set("search", params.search);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<PutawayTaskBoardResponse>(`${BASE}/board${qs ? `?${qs}` : ""}`);
  },

  get(guid: string) {
    return apiFetch<PutawayTaskResponse>(`${BASE}/${guid}`);
  },

  create(payload: PutawayTaskCreate) {
    return apiFetch<PutawayTaskResponse>(BASE, { method: "POST", body: payload });
  },

  update(guid: string, payload: PutawayTaskUpdate) {
    return apiFetch<PutawayTaskResponse>(`${BASE}/${guid}`, { method: "PATCH", body: payload });
  },

  delete(guid: string) {
    return apiFetch<null>(`${BASE}/${guid}`, { method: "DELETE" });
  },

  // Asks the Putaway Planner Agent to score the warehouse's storage locations.
  // Takes no body. Persists its answer onto the task and leaves the status at
  // "pending", so call it once per task, not once per modal open — and only
  // while the task is still pending, since any other status is a 409.
  suggestLocation(taskGuid: string) {
    return apiFetch<SuggestLocationResponse>(`${BASE}/${taskGuid}/suggest-location`, {
      method: "POST",
    });
  },

  // Runs the same agent over every pending task that has no suggestion yet.
  // Takes no body, and is blocking — one LLM call per task, sequentially — so
  // the backend caps how many it will plan in a single call. Fired once from the
  // upload wizards' success screen, not from the board.
  suggestPending() {
    return apiFetch<SuggestPendingLocationsResponse>(`${BASE}/suggest-pending`, {
      method: "POST",
    });
  },

  confirmPlacement(taskGuid: string, locationGuid?: string) {
    return apiFetch<PutawayTaskResponse>(`${BASE}/${taskGuid}/confirm-placement`, {
      method: "POST",
      body: locationGuid ? { location_guid: locationGuid } : {},
    });
  },
};
