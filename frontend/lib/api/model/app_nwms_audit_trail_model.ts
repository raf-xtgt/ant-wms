export interface AuditTrailEvent {
  stage: "onboarded" | "received" | "putaway" | "shipped" | "classified" | "reslot";
  /** Finer than `stage` — repeats only roll up into one card when they share a group. */
  group: string;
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
