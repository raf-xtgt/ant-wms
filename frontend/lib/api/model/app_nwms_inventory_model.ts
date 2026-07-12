export interface InventoryCreate {
  product_guid: string;
  quantity_on_hand: number;
  batch_guid?: string | null;
  layout_node_location_guid?: string | null;
}

export interface InventoryUpdate {
  quantity_on_hand?: number;
  batch_guid?: string | null;
  layout_node_location_guid?: string | null;
}

export interface InventoryResponse {
  guid: string;
  tenant_guid: string;
  product_guid: string;
  batch_guid: string | null;
  layout_node_location_guid: string | null;
  quantity_on_hand: number;
  last_movement_date: string;
  created_date: string;
}
