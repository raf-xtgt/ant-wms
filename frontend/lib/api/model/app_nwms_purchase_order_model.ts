export type PurchaseOrderDocStatus = "DRAFT" | "FINAL";

/**
 * Derived from how much of the PO has actually been received — recomputed by the
 * matching step on every linked GRN finalize, never set from the PO tab.
 */
export type PurchaseOrderStatus = "open" | "partially_received" | "closed";

export interface PurchaseOrderCreate {
  // No po_number — the backend assigns it ("PO-10000" upwards, per tenant).
  supplier_entity_guid: string;
  warehouse_guid: string;
  created_by?: string | null;
}

export interface PurchaseOrderUpdate {
  // No doc_status — it only moves via purchaseOrderService.finalize().
  // No status either — it is derived from real receipts, so letting a client set
  // it by hand would let the document disagree with its own line items.
  supplier_entity_guid?: string;
  warehouse_guid?: string;
}

export interface PurchaseOrderResponse {
  guid: string;
  tenant_guid: string;
  po_number: string;
  supplier_entity_guid: string;
  warehouse_guid: string;
  status: string;
  doc_status: PurchaseOrderDocStatus;
  created_by: string | null;
  created_date: string;
  item_count: number;
}
