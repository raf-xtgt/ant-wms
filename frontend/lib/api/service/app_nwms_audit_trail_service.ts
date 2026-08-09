import { API_MDA_PREFIX } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type { AuditTrailResponse } from "@/lib/api/model";

const BASE = `${API_MDA_PREFIX}/audit-trail`;

export const auditTrailService = {
  get(sku: string) {
    return apiFetch<AuditTrailResponse>(`${BASE}/${encodeURIComponent(sku)}`);
  },
};
