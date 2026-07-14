export interface WhLayoutNodeCreate {
  warehouse_guid: string;
  floor_guid: string;
  category: string;
  type: string;
  name: string;
  x: number;
  y: number;
  w: number;
  h: number;
  row_code?: string | null;
  aisle_code?: string | null;
  shelves_count?: number | null;
  bins_per_shelf?: number | null;
}

export interface WhLayoutNodeUpdate {
  category?: string;
  type?: string;
  name?: string;
  x?: number;
  y?: number;
  w?: number;
  h?: number;
  row_code?: string | null;
  aisle_code?: string | null;
  shelves_count?: number | null;
  bins_per_shelf?: number | null;
}

export interface WhLayoutNodeResponse {
  guid: string;
  tenant_guid: string;
  warehouse_guid: string;
  floor_guid: string;
  running_number: string | null;
  category: string;
  type: string;
  name: string;
  x: number;
  y: number;
  w: number;
  h: number;
  row_code: string | null;
  aisle_code: string | null;
  shelves_count: number | null;
  bins_per_shelf: number | null;
  created_date: string;
  updated_date: string;
}

export interface WhLayoutNodeSyncItem {
  category: string;
  type: string;
  name: string;
  x: number;
  y: number;
  w: number;
  h: number;
  row_code?: string | null;
  aisle_code?: string | null;
  shelves_count?: number | null;
  bins_per_shelf?: number | null;
}

export interface WhLayoutNodeSync {
  floor_guid: string;
  warehouse_guid: string;
  nodes: WhLayoutNodeSyncItem[];
}

