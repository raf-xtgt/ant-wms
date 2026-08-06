import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type {
  ShuffleTaskBoardResponse,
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

  /**
   * Board rows with product SKU/name and both location codes joined in.
   * The plain `list()` returns bare GUIDs, so any human-readable table wants
   * this one instead.
   */
  getBoard(params?: {
    warehouse_guid?: string;
    status?: string;
    search?: string;
    skip?: number;
    limit?: number;
  }) {
    const q = new URLSearchParams();
    if (params?.warehouse_guid) q.set("warehouse_guid", params.warehouse_guid);
    if (params?.status) q.set("status", params.status);
    if (params?.search) q.set("search", params.search);
    if (params?.skip !== undefined) q.set("skip", String(params.skip));
    if (params?.limit !== undefined) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<ShuffleTaskBoardResponse>(`${BASE}/board${qs ? `?${qs}` : ""}`);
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

  /**
   * Completes a task and clears its `reslot-candidate` tag in DataHub.
   *
   * Use this rather than PATCHing status to "completed" — the tag clearing only
   * happens on this path, so a raw status update leaves a stale tag hanging on
   * the SKU entity. Rejects with 409 unless the task is still "pending".
   */
  complete(guid: string) {
    return apiFetch<ShuffleTaskResponse>(`${BASE}/${guid}/complete`, { method: "POST" });
  },
};
