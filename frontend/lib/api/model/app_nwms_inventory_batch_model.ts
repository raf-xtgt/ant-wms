export interface InventoryBatchCreate {
  batch_number: string;
  product_guid: string;
  expiration_date?: string | null;
  manufactured_date?: string | null;
}

export interface InventoryBatchUpdate {
  expiration_date?: string | null;
  manufactured_date?: string | null;
}

export interface InventoryBatchResponse {
  guid: string;
  tenant_guid: string;
  product_guid: string;
  batch_number: string;
  expiration_date: string | null;
  manufactured_date: string | null;
  created_date: string;
}
