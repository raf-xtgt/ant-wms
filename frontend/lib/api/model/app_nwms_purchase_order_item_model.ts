export interface PurchaseOrderItemCreate {
  po_guid: string;
  product_guid: string;
  quantity_ordered: number;
}

export interface PurchaseOrderItemUpdate {
  // No product_guid — a line's product is fixed once created; changing it would
  // silently retarget any GRN line already matched against it.
  // No quantity_received — that is accumulated by the matching step from real
  // receipts, never set by hand.
  quantity_ordered?: number;
}

export interface PurchaseOrderItemResponse {
  guid: string;
  tenant_guid: string;
  po_guid: string;
  product_guid: string;
  quantity_ordered: number;
  quantity_received: number;
  created_date: string;
}

/**
 * What `GET /purchase-order-items` returns — the plain row plus the joined
 * display fields the detail table renders. Create/update/get still return
 * `PurchaseOrderItemResponse`.
 */
export interface PurchaseOrderItemListResponse extends PurchaseOrderItemResponse {
  product_sku: string;
  product_name: string;
}
