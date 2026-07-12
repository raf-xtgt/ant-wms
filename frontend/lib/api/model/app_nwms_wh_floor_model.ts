export interface WhFloorCreate {
  floor_code: string;
  wh_guid: string;
  grid_width?: number;
  grid_height?: number;
}

export interface WhFloorUpdate {
  floor_code?: string;
  grid_width?: number;
  grid_height?: number;
  status?: "active" | "inactive";
}

export interface WhFloorResponse {
  guid: string;
  wh_guid: string;
  tenant_guid: string;
  floor_code: string;
  status: string;
  grid_width: number;
  grid_height: number;
  created_date: string;
}
