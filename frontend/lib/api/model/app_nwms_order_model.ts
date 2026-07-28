export interface OrderCreate {
  warehouse_guid: string;
  channel?: string | null;
  order_date?: string | null;
}

export interface OrderUpdate {
  channel?: string | null;
  status?: "pending" | "picking" | "packed" | "shipped" | "cancelled";
}

export interface OrderResponse {
  guid: string;
  tenant_guid: string;
  warehouse_guid: string;
  order_number: string;
  channel: string | null;
  status: string;
  order_date: string;
  created_date: string;
}
