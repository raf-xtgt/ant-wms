export interface WarehouseCreate {
  name: string;
  address?: string | null;
}

export interface WarehouseUpdate {
  name?: string;
  address?: string | null;
  status?: "active" | "inactive";
}

export interface WarehouseResponse {
  guid: string;
  tenant_guid: string;
  name: string;
  address: string | null;
  status: string;
  created_date: string;
}
