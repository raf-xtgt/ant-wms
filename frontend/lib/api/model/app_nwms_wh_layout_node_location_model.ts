export interface WhLayoutNodeLocationCreate {
  layout_node_guid: string;
  location_code: string;
  row_code: string;
  aisle_code: string;
  shelf_number: number;
  bin_number: number;
  qr_code_token: string;
}

export interface WhLayoutNodeLocationUpdate {
  location_code?: string;
  status?: "active" | "inactive";
}

export interface WhLayoutNodeLocationResponse {
  guid: string;
  tenant_guid: string;
  layout_node_guid: string;
  location_code: string;
  row_code: string;
  aisle_code: string;
  shelf_number: number;
  bin_number: number;
  qr_code_token: string;
  status: string;
  created_date: string;
}
