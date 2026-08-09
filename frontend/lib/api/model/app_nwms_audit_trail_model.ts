export interface AuditTrailEvent {
  stage: "onboarded" | "received" | "putaway" | "shipped" | "classified" | "reslot";
  label: string;
  detail: string | null;
  timestamp: string | null;
  agent: string | null;
  datahub_note: string | null;
}

export interface AuditTrailResponse {
  sku: string;
  product_name: string;
  events: AuditTrailEvent[];
}
