export interface UserResponse {
  guid: string;
  email: string;
  phone: string | null;
  status: string;
  created_date: string;
}

export interface UserWithTenantResponse extends UserResponse {
  active_tenant_guid?: string | null;
  active_role?: string | null;
}

export interface TenantResponse {
  guid: string;
  code: string;
  name: string;
  domain_name: string | null;
  status: string;
  created_date: string;
}

export interface SetupTestTenantResponse {
  access_token: string;
  token_type: string;
  user: UserResponse;
  tenant: TenantResponse;
}
