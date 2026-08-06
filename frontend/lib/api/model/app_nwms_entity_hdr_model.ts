/**
 * Suppliers and buyers share one table. Only the SUPPLIER side has a UI today
 * (the New PO drawer's inline quick-create) — the type stays generic because the
 * schema is, and a Buyers surface lands with the outbound-order work.
 */
export type EntityType = "SUPPLIER" | "BUYER";

export interface EntityHdrCreate {
  entity_type: EntityType;
  name: string;
  address?: string | null;
  phone?: string | null;
  email?: string | null;
}

export interface EntityHdrUpdate {
  entity_type?: EntityType;
  name?: string;
  address?: string | null;
  phone?: string | null;
  email?: string | null;
  status?: "active" | "inactive";
}

export interface EntityHdrResponse {
  guid: string;
  tenant_guid: string;
  entity_type: EntityType;
  name: string;
  address: string | null;
  phone: string | null;
  email: string | null;
  status: string;
  created_date: string;
}
