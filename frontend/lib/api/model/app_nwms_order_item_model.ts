export interface OrderItemCreate {
  order_guid: string;
  product_guid: string;
  quantity_requested: number;
}

export interface OrderItemUpdate {
  quantity_picked?: number;
}

export interface OrderItemResponse {
  guid: string;
  tenant_guid: string;
  order_guid: string;
  product_guid: string;
  quantity_requested: number;
  quantity_picked: number;
  created_date: string;
}
