/**
 * On-demand agent cycle triggers.
 *
 * These mirror the Pydantic models declared inline in
 * `app/routers/app_nwms_agents_router.py` — unlike every other resource, the
 * agent schemas don't live in `app/schemas/`.
 */

/**
 * One assertion that was failing when the trust gate looked.
 *
 * The backend types this as a bare `list[dict]`, but the producer
 * (`datahub_trust_publisher.py`) always emits exactly these four keys, and the
 * backend tests assert on them — so it's worth typing on this side even though
 * the server hasn't modelled it.
 */
export interface FailingAssertion {
  assertion_urn: string;
  type: string;
  description: string | null;
  dataset_urn: string;
}

export interface TrustGateResponse {
  trusted: boolean;
  failing_assertions: FailingAssertion[];
  datasets_checked: string[];
}

export interface DataHubDeclineResponse {
  status: string;
  document_urn: string | null;
  error: string | null;
}

export interface SkuChangeResponse {
  sku: string;
  previous_classification: string | null;
  new_classification: string;
  rationale: string;
  /** A write status — "ok" or "failed" — NOT a URN. */
  datahub_tag: string;
  /** A write status — "ok" or "failed" — NOT a URN. */
  datahub_doc: string;
}

export interface MarketTrendCycleResponse {
  status: "classified" | "declined";
  eligible_count: number;
  classified_count: number;
  skipped_count: number;
  trust_gate: TrustGateResponse | null;
  changes: SkuChangeResponse[];
  datahub_decline: DataHubDeclineResponse | null;
  errors: string[];
}

export interface OptimizationTaskResponse {
  task_guid: string;
  sku: string;
  from_location: string;
  to_location: string;
  quantity: number;
  priority: string;
  reason: string;
  datahub_tag: string;
  datahub_doc: string;
  datahub_process: string;
}

/**
 * Why one SKU was skipped by the staleness gate.
 *
 * Both timestamps are null when the skip was for a missing lineage edge rather
 * than an assertion failure — there was nothing to compare.
 */
export interface StaleSkippedSkuResponse {
  sku: string;
  reason: string | null;
  lineage_timestamp_ms: number | null;
  assertion_failure_after_ms: number | null;
}

export interface WarehouseOptimizationCycleResponse {
  status: "optimized" | "no_candidates";
  eligible_count: number;
  stale_skipped_count: number;
  already_tagged_count: number;
  well_placed_count: number;
  tasks_created: number;
  tasks: OptimizationTaskResponse[];
  stale_skipped: StaleSkippedSkuResponse[];
  errors: string[];
}
