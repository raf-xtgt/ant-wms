export interface PickingStepCreate {
  route_guid: string;
  step_sequence: number;
  product_guid: string;
  location_guid: string;
  quantity_to_pick: number;
}

export interface PickingStepUpdate {
  quantity_actually_picked?: number;
  status?: "pending" | "in-progress" | "completed" | "skipped";
}

export interface PickingStepResponse {
  guid: string;
  tenant_guid: string;
  route_guid: string;
  step_sequence: number;
  product_guid: string;
  location_guid: string;
  quantity_to_pick: number;
  quantity_actually_picked: number;
  status: string;
  created_date: string;
}
