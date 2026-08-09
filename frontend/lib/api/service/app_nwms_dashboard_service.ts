import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type { DashboardSummaryResponse } from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/dashboard`;

export const dashboardService = {
  getSummary() {
    return apiFetch<DashboardSummaryResponse>(`${BASE}/summary`);
  },
};
