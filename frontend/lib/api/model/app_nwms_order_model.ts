export interface OrderCreate {
  order_number: string;
  channel?: string | null;
  order_date?: string | null;
}

export interface OrderUpdate {
  channel?: string | null;
  status?: "pending" | "processing" | "picked" | "shipped" | "cancelled";
}

export interface OrderResponse {
  guid: string;
  tenant_guid: string;
  order_number: string;
  channel: string | null;
  status: string;
  order_date: string;
  created_date: string;
}
