import { API_BASE_URL } from "@/lib/api/constants";
import { apiFetch } from "@/lib/utils";
import type { SetupTestTenantResponse, UserWithTenantResponse } from "@/lib/api/model";

export const authService = {
  setupTestTenant() {
    return apiFetch<SetupTestTenantResponse>(`${API_BASE_URL}/auth/setup-test-tenant`, {
      method: "POST",
    });
  },

  getMe() {
    return apiFetch<UserWithTenantResponse>(`${API_BASE_URL}/auth/me`);
  },
};
