"""Deterministic DataHub I/O for the Warehouse Optimization Agent.

Responsibilities:

1. **Read demand tags** — fetch the demand-classification tag on a per-SKU entity.
2. **Read reslot-candidate tag** — check if a SKU already has an open reslot-candidate.
3. **Staleness check** — read lineage aspect on a SKU entity to find the
   auditStamp timestamp of the edge Market Trend Analyst wrote, then check
   whether any assertion on the source dataset recorded a FAILURE *after* that
   timestamp.
4. **Write reslot-candidate tag** — add (not replace) to the SKU entity.
5. **Write rationale document** — keyed by shuffle-task GUID (not SKU).
6. **Write decision process entity** — the Decision Provenance extension
   (agent_specifications.md §7): a terminal `DataJob` carrying the scoring
   breakdown, with the classified SKU entity as its only input and no output
   dataset at all.
7. **Clear reslot-candidate / apply reslot-resolved** — on task completion.

Mirrors datahub_putaway_publisher.py and datahub_trend_publisher.py structure.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Optional

from app.agents.datahub_client import (
    ACTOR_OPTIMIZATION,
    AGENT_FLOW_PLATFORM,
    DECISION_FLOW_NAME,
    DOMAIN_WAREHOUSE_OPS,
    ENV,
    OWNERSHIP_TYPE_AI_AGENT,
    SKU_PLATFORM,
    build_client,
    dataset_urn,
    decision_process_job_name,
    sku_dataset_urn,
)
from app.services.datahub_trend_publisher import (
    FRESHNESS_ASSERTION_URN_PREFIX,
    tenant_freshness_assertion_urn,
)

if TYPE_CHECKING:
    from datahub.sdk import DataFlow
    from datahub.sdk.main_client import DataHubClient

logger = logging.getLogger(__name__)

# Tags this agent reads / writes.
DEMAND_TAGS = frozenset({"trending-up", "declining-demand", "stable-demand"})
RESLOT_CANDIDATE_TAG = "reslot-candidate"
RESLOT_RESOLVED_TAG = "reslot-resolved"

# Source dataset URNs — the lineage edge points FROM these.
ORDER_DATASET_URN = str(dataset_urn("app_nwms_order"))
ORDER_ITEM_DATASET_URN = str(dataset_urn("app_nwms_order_item"))


@dataclass(frozen=True)
class StalenessResult:
    """Outcome of the per-SKU staleness check."""

    stale: bool
    reason: str | None = None
    lineage_timestamp_ms: int | None = None
    assertion_failure_after_ms: int | None = None


@dataclass(frozen=True)
class OptimizationPublishResult:
    """What the service records for one shuffle task's DataHub writes."""

    status: str  # "ok" | "failed"
    tag_written: bool = False
    document_urn: Optional[str] = None
    error: Optional[str] = None


def _rationale_document_id(task_guid: uuid.UUID | str) -> str:
    """Deterministic document ID keyed by shuffle-task GUID.

    One document per task (a SKU can have multiple tasks across different
    from-locations), not one per SKU like Putaway Planner's.
    """
    return f"ant-wms-optimization-rationale-{task_guid}"


class DataHubOptimizationPublisher:
    """Deterministic DataHub I/O for the Warehouse Optimization Agent.

    Client is built lazily. Tests inject a fake.
    """

    def __init__(self, client: "DataHubClient | None" = None) -> None:
        self._client = client

    @property
    def client(self) -> "DataHubClient":
        if self._client is None:
            self._client = build_client()
        return self._client

    # ------------------------------------------------------------------
    # Read: demand tag on a per-SKU entity
    # ------------------------------------------------------------------

    def read_demand_tag(self, tenant_guid: uuid.UUID | str, sku: str) -> str | None:
        """Read the demand-classification tag on a per-SKU entity.

        Returns the tag string or None if entity doesn't exist / no demand tag /
        DataHub unreachable.
        """
        urn = str(sku_dataset_urn(tenant_guid, sku))
        try:
            tags = self.client._graph.get_tags(entity_urn=urn)
            if tags is None:
                return None
            # tags is a GlobalTagsClass with .tags list of TagAssociationClass
            for assoc in getattr(tags, "tags", []):
                tag_urn = str(getattr(assoc, "tag", ""))
                # tag URN looks like "urn:li:tag:trending-up"
                tag_name = tag_urn.split(":")[-1] if ":" in tag_urn else tag_urn
                if tag_name in DEMAND_TAGS:
                    return tag_name
        except Exception as exc:
            logger.debug("Could not read demand tag for %s/%s: %s", tenant_guid, sku, exc)
        return None

    # ------------------------------------------------------------------
    # Read: check if SKU already has reslot-candidate tag
    # ------------------------------------------------------------------

    def has_reslot_candidate_tag(self, tenant_guid: uuid.UUID | str, sku: str) -> bool:
        """Check if the per-SKU entity already carries reslot-candidate."""
        urn = str(sku_dataset_urn(tenant_guid, sku))
        try:
            tags = self.client._graph.get_tags(entity_urn=urn)
            if tags is None:
                return False
            for assoc in getattr(tags, "tags", []):
                tag_urn = str(getattr(assoc, "tag", ""))
                tag_name = tag_urn.split(":")[-1] if ":" in tag_urn else tag_urn
                if tag_name == RESLOT_CANDIDATE_TAG:
                    return True
        except Exception as exc:
            logger.debug("Could not check reslot-candidate for %s/%s: %s", tenant_guid, sku, exc)
        return False

    # ------------------------------------------------------------------
    # Staleness check: lineage timestamp vs assertion history
    # ------------------------------------------------------------------

    def check_staleness(self, tenant_guid: uuid.UUID | str, sku: str) -> StalenessResult:
        """Per-SKU staleness check (agent_specifications.md §6 step 2).

        1. Read UpstreamLineage aspect on the SKU entity.
        2. Find the edge whose upstream matches app_nwms_order / app_nwms_order_item.
        3. Extract auditStamp.time (ms) as "when classification was made."
        4. Fetch assertion run-event history on the source dataset.
        5. If any FAILURE event has timestamp > lineage edge timestamp → stale.

        Returns StalenessResult(stale=True/False).
        If no lineage edge exists → treat as stale (no provenance to trust).
        """
        urn = str(sku_dataset_urn(tenant_guid, sku))

        # Step 1-3: Read lineage aspect
        lineage_ts_ms = self._read_lineage_timestamp(urn)
        if lineage_ts_ms is None:
            return StalenessResult(
                stale=True,
                reason="No lineage edge found on SKU entity (classification predates lineage-write retrofit, or never classified)",
            )

        # Step 4-5: Check assertion history after lineage timestamp
        source_urns = [ORDER_DATASET_URN, ORDER_ITEM_DATASET_URN]
        failure_after = self._find_assertion_failure_after(
            source_urns, lineage_ts_ms, tenant_guid
        )
        if failure_after is not None:
            return StalenessResult(
                stale=True,
                reason=f"Assertion failure at {failure_after}ms is after classification at {lineage_ts_ms}ms",
                lineage_timestamp_ms=lineage_ts_ms,
                assertion_failure_after_ms=failure_after,
            )

        return StalenessResult(stale=False, lineage_timestamp_ms=lineage_ts_ms)

    def _read_lineage_timestamp(self, entity_urn: str) -> int | None:
        """Read the UpstreamLineage aspect and extract the auditStamp.time
        of the edge whose upstream matches order/order_item datasets.

        Uses get_aspect() which is the standard DataHub SDK method.
        Returns timestamp in milliseconds, or None if no matching edge.
        """
        from datahub.metadata.schema_classes import UpstreamLineageClass

        try:
            aspect = self.client._graph.get_aspect(
                entity_urn=entity_urn,
                aspect_type=UpstreamLineageClass,
            )
            if aspect is None:
                return None

            # aspect is an UpstreamLineageClass with .upstreams list
            upstreams = getattr(aspect, "upstreams", None)
            if not upstreams:
                return None

            for upstream_entry in upstreams:
                ds = str(getattr(upstream_entry, "dataset", ""))
                if "app_nwms_order" in ds:
                    # Found the edge from Market Trend Analyst's step 9
                    audit = getattr(upstream_entry, "auditStamp", None)
                    if audit:
                        return getattr(audit, "time", None)
                    # Fallback: check created field
                    created = getattr(upstream_entry, "created", None)
                    if created:
                        return getattr(created, "time", None)

        except Exception as exc:
            logger.debug("Could not read lineage for %s: %s", entity_urn, exc)

        return None

    def _find_assertion_failure_after(
        self, source_urns: list[str], after_ms: int, tenant_guid: uuid.UUID | str
    ) -> int | None:
        """Check assertion run-event history on source datasets.

        Returns the timestamp (ms) of the first FAILURE after `after_ms`,
        or None if no such failure exists.
        """
        own_freshness_urn = tenant_freshness_assertion_urn(tenant_guid)
        for urn in source_urns:
            failure_ts = self._check_assertions_for_dataset(
                urn, after_ms, own_freshness_urn
            )
            if failure_ts is not None:
                return failure_ts
        return None

    def _check_assertions_for_dataset(
        self, urn: str, after_ms: int, own_freshness_urn: str
    ) -> int | None:
        """Fetch assertion run events with timestamps and find any FAILURE after after_ms.

        Unlike Market Trend Analyst's trust gate (which only checks the latest
        result), this requests multiple run events to find failures that happened
        after a specific point in time.
        """
        query = """
        query SearchDatasetAssertions($query: String!, $orFilters: [AndFilterInput!], $start: Int!, $count: Int!, $runEventsLimit: Int!) {
            searchAcrossEntities(input: { query: $query, types: [ASSERTION], orFilters: $orFilters, start: $start, count: $count, searchFlags: { skipHighlighting: true, skipCache: true } }) {
                total
                searchResults {
                    entity {
                        ... on Assertion {
                            urn
                            info { type description }
                            runEvents(status: COMPLETE, limit: $runEventsLimit) {
                                runEvents {
                                    timestampMillis
                                    result { type }
                                }
                            }
                        }
                    }
                }
            }
        }
        """
        variables = {
            "query": "*",
            "orFilters": [{"and": [{"field": "entity", "values": [urn], "condition": "EQUAL"}]}],
            "start": 0,
            "count": 20,
            "runEventsLimit": 10,  # More than 1 — need history, not just latest
        }

        try:
            raw = self.client._graph.execute_graphql(query=query, variables=variables)
            search_result = raw.get("searchAcrossEntities", {})
            search_results = search_result.get("searchResults", [])

            for sr in search_results:
                entity = sr.get("entity", {})
                entity_urn = str(entity.get("urn", ""))
                # Order-freshness assertions are per-tenant but all attach to the
                # same shared app_nwms_order dataset, so this scan sees every
                # tenant's. Without this guard another tenant's routine freshness
                # FAILURE would mark *our* SKUs stale. (The prefix also covers the
                # legacy pre-tenant assertion URN.)
                if (
                    entity_urn.startswith(FRESHNESS_ASSERTION_URN_PREFIX)
                    and entity_urn != own_freshness_urn
                ):
                    continue
                run_events_wrapper = entity.get("runEvents", {}) or {}
                events = run_events_wrapper.get("runEvents", []) or []

                for event in events:
                    result_type = (event.get("result") or {}).get("type")
                    event_ts = event.get("timestampMillis")
                    if result_type == "FAILURE" and event_ts is not None:
                        if event_ts > after_ms:
                            return event_ts

        except Exception as exc:
            logger.warning(
                "Failed to check assertion history on %s: %s — treating as stale",
                urn,
                exc,
            )
            # If we can't check, treat as stale (defensive)
            return int(time.time() * 1000)

        return None

    # ------------------------------------------------------------------
    # Shared: merge with whatever another agent already put on this entity
    # ------------------------------------------------------------------

    def _merge_owners_and_domain(self, urn: str) -> tuple[list[tuple[str, str]], str]:
        """Read this SKU entity's current owners/domain and merge this agent
        into them, rather than replacing them.

        Market Trend Analyst writes to the same per-SKU entity (with its own
        owner and domain) before this agent ever touches it. `Dataset(...)` +
        `entities.upsert()` sets an entity's full desired state on every call —
        DataHub's own SDK warns "this operation will partially overwrite the
        existing entity" for exactly this reason. Without this merge, every
        write here would silently erase Market Trend Analyst's ownership claim,
        which is the opposite of what an auditable multi-agent trail needs.
        """
        from datahub.metadata.schema_classes import DomainsClass, OwnershipClass

        owners: list[tuple[str, str]] = []
        domain = DOMAIN_WAREHOUSE_OPS
        try:
            existing_ownership = self.client._graph.get_aspect(
                entity_urn=urn, aspect_type=OwnershipClass
            )
            if existing_ownership:
                for owner in existing_ownership.owners:
                    owner_urn = str(owner.owner)
                    type_urn = str(owner.typeUrn or owner.type)
                    if owner_urn != str(ACTOR_OPTIMIZATION):
                        owners.append((owner_urn, type_urn))

            existing_domains = self.client._graph.get_aspect(
                entity_urn=urn, aspect_type=DomainsClass
            )
            if existing_domains and existing_domains.domains:
                # Keep whichever domain is already there rather than reassigning
                # it to Warehouse Ops every time this agent runs.
                domain = existing_domains.domains[0]
        except Exception as exc:
            logger.debug("Could not read existing owners/domain for %s: %s", urn, exc)

        owners.append((str(ACTOR_OPTIMIZATION), OWNERSHIP_TYPE_AI_AGENT))
        return owners, domain

    # ------------------------------------------------------------------
    # Write: apply reslot-candidate tag (ADD, don't replace demand tag)
    # ------------------------------------------------------------------

    def write_reslot_candidate_tag(
        self,
        *,
        tenant_guid: uuid.UUID | str,
        sku: str,
        product_name: str,
        existing_demand_tag: str | None,
    ) -> OptimizationPublishResult:
        """Add reslot-candidate to the SKU entity alongside its demand tag.

        Both tags coexist — they're not mutually exclusive per the tag taxonomy.
        """
        from datahub.metadata.urns import TagUrn
        from datahub.sdk.dataset import Dataset

        tags = [TagUrn(RESLOT_CANDIDATE_TAG)]
        if existing_demand_tag:
            tags.append(TagUrn(existing_demand_tag))

        urn = str(sku_dataset_urn(tenant_guid, sku))
        owners, domain = self._merge_owners_and_domain(urn)

        try:
            dataset = Dataset(
                platform=SKU_PLATFORM,
                name=f"{tenant_guid}.{sku}",
                env="PROD",
                display_name=f"SKU: {sku} ({product_name})",
                description=(
                    f"Per-SKU entity for '{product_name}'. Tenant: {tenant_guid}"
                ),
                subtype="SKU",
                domain=domain,
                owners=owners,
                tags=tags,
            )
            self.client.entities.upsert(dataset)
        except Exception as exc:
            logger.warning("Failed to write reslot-candidate for SKU %s: %s", sku, exc)
            return OptimizationPublishResult(
                status="failed", error=f"{type(exc).__name__}: {exc}"
            )

        return OptimizationPublishResult(status="ok", tag_written=True)

    # ------------------------------------------------------------------
    # Write: rationale document keyed by task GUID
    # ------------------------------------------------------------------

    def publish_rationale(
        self,
        *,
        tenant_guid: uuid.UUID | str,
        task_guid: uuid.UUID | str,
        sku: str,
        product_name: str,
        from_location_code: str,
        to_location_code: str,
        from_pick_path_cost: float,
        to_pick_path_cost: float,
        demand_tag: str | None,
        priority: str,
        reason: str,
        quantity: int,
    ) -> OptimizationPublishResult:
        """Upsert a rationale document for this shuffle task."""
        from datahub.sdk.document import Document

        sku_urn = str(sku_dataset_urn(tenant_guid, sku))
        doc_id = _rationale_document_id(task_guid)

        text = _rationale_markdown(
            sku=sku,
            product_name=product_name,
            from_location_code=from_location_code,
            to_location_code=to_location_code,
            from_pick_path_cost=from_pick_path_cost,
            to_pick_path_cost=to_pick_path_cost,
            demand_tag=demand_tag,
            priority=priority,
            reason=reason,
            quantity=quantity,
            tenant_guid=tenant_guid,
            task_guid=task_guid,
        )

        try:
            self.client.entities.upsert(
                Document.create_document(
                    id=doc_id,
                    title=f"Reslot recommendation — {sku}: {from_location_code} → {to_location_code}",
                    text=text,
                    subtype="Reference",
                    related_assets=[sku_urn],
                    owners=[str(ACTOR_OPTIMIZATION)],
                )
            )
        except Exception as exc:
            logger.warning("Failed to publish optimization rationale for task %s: %s", task_guid, exc)
            return OptimizationPublishResult(
                status="failed", error=f"{type(exc).__name__}: {exc}"
            )

        document_urn = f"urn:li:document:{doc_id}"
        return OptimizationPublishResult(status="ok", tag_written=True, document_urn=document_urn)

    # ------------------------------------------------------------------
    # Write: the decision as a terminal process entity (§7)
    # ------------------------------------------------------------------

    def publish_decision_process(
        self,
        *,
        tenant_guid: uuid.UUID | str,
        task_guid: uuid.UUID | str,
        sku: str,
        from_location_code: str,
        to_location_code: str,
        from_pick_path_cost: float,
        to_pick_path_cost: float,
        demand_tag: str | None,
        consolidation_bonus_applied: bool,
        priority: str,
    ) -> OptimizationPublishResult:
        """Register this shuffle recommendation as a process entity (§7).

        The classified SKU entity is the process node's *only* input, and there
        is deliberately no output dataset — this is a terminal node. A shuffle
        task is a transient Postgres row cleared on completion, not a queryable
        dataset worth minting a permanent entity for, and the custom properties
        below already carry everything a downstream entity would have shown.

        Note what this is *not*, versus the Data Engineer Agent's code-generation
        process entity (§3): there is no `script_path`, because a scored decision
        has no re-runnable artifact behind it — the entity's own properties are
        the artifact. The absence of that key is load-bearing, not an oversight.

        Nothing else ever writes to this URN (it's minted per shuffle task), so
        unlike the SKU-entity writes above it needs no owner/domain merge.
        """
        from datahub.sdk import DataFlow, DataJob

        sku_urn = sku_dataset_urn(tenant_guid, sku)

        try:
            flow = self._upsert_decision_flow()
            job = DataJob(
                name=decision_process_job_name(tenant_guid, task_guid),
                flow=flow,
                display_name=f"Reslot decision — {sku}: {from_location_code} → {to_location_code}",
                description=(
                    f"Scored reslot decision for `{sku}`, moving it from "
                    f"`{from_location_code}` (pick-path-cost {from_pick_path_cost:.1f}) "
                    f"to `{to_location_code}` (pick-path-cost {to_pick_path_cost:.1f}).\n\n"
                    f"Demand-tag bias applied: {demand_tag or 'none'}. "
                    f"Consolidation bonus applied: "
                    f"{'yes' if consolidation_bonus_applied else 'no'}. "
                    f"Priority: {priority}.\n\n"
                    f"Produced shuffle task `{task_guid}`. A one-time decision, not a "
                    "re-runnable transform — this node has no output dataset."
                ),
                subtype="Decision",
                domain=DOMAIN_WAREHOUSE_OPS,
                owners=[(ACTOR_OPTIMIZATION, OWNERSHIP_TYPE_AI_AGENT)],
                # The classified SKU entity in, nothing out. `outlets` is omitted
                # rather than passed as `[]` — both emit the same aspect, but
                # omitting it is the honest way to write "no output dataset",
                # and reads as a deliberate contrast against §3's explicit
                # `outlets=[...]` when the two are put side by side.
                inlets=[sku_urn],
                # This *is* the scoring breakdown §7 step 2 asks for. Every input
                # behind the decision is already a scalar, so there's no second
                # `scoring_breakdown` JSON blob to assemble — nesting them would
                # only make them unreadable in DataHub's Properties tab.
                custom_properties={
                    "generated_by": str(ACTOR_OPTIMIZATION),
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "shuffle_task_guid": str(task_guid),
                    "from_location": from_location_code,
                    "to_location": to_location_code,
                    "from_pick_path_cost": f"{from_pick_path_cost:.2f}",
                    "to_pick_path_cost": f"{to_pick_path_cost:.2f}",
                    "demand_tag_bias": demand_tag or "none",
                    "consolidation_bonus_applied": str(consolidation_bonus_applied),
                    "priority": priority,
                },
            )
            self.client.entities.upsert(job)
        except Exception as exc:
            logger.warning(
                "Failed to publish decision process for task %s: %s", task_guid, exc
            )
            return OptimizationPublishResult(
                status="failed", error=f"{type(exc).__name__}: {exc}"
            )

        logger.info(
            "Registered reslot decision process %s (terminal, one inlet: %s)",
            job.urn,
            sku_urn,
        )
        return OptimizationPublishResult(status="ok")

    def _upsert_decision_flow(self) -> "DataFlow":
        """One flow for every reslot decision, ever — same URN, static properties.

        Re-upserting it per task is cheap and idempotent (same reasoning as the
        code-generation extension's `_upsert_flow`), and it means the flow exists
        even on a DataHub that never ran the bootstrap script.
        """
        from datahub.sdk import DataFlow

        flow = DataFlow(
            platform=AGENT_FLOW_PLATFORM,
            name=DECISION_FLOW_NAME,
            env=ENV,
            display_name="Ant WMS warehouse optimization",
            description=(
                "The Warehouse Optimization Agent's reslot decisions. Each shuffle "
                "task is one job inside this flow, carrying the scoring breakdown "
                "behind that decision and sitting downstream of the classified SKU "
                "entity that justified it. Terminal by design — a decision produces "
                "a Postgres row, not a dataset."
            ),
            subtype="Pipeline",
            domain=DOMAIN_WAREHOUSE_OPS,
            owners=[(ACTOR_OPTIMIZATION, OWNERSHIP_TYPE_AI_AGENT)],
        )
        self.client.entities.upsert(flow)
        return flow

    # ------------------------------------------------------------------
    # Completion: swap reslot-candidate for reslot-resolved
    # ------------------------------------------------------------------

    def complete_task_tags(
        self,
        *,
        tenant_guid: uuid.UUID | str,
        sku: str,
        product_name: str,
        existing_demand_tag: str | None,
    ) -> OptimizationPublishResult:
        """On task completion: replace reslot-candidate with reslot-resolved.

        reslot-resolved stays applied — there's no next-cycle trigger to clear
        it, and that's fine: it's a closed-history marker, not a transient
        status. write_reslot_candidate_tag() rebuilds the tags list from
        scratch when this SKU next becomes a candidate, which is what
        naturally clears it — the same "clear old, then apply new" pattern the
        demand tags already use, just triggered by the next reslot rather than
        the next classification cycle.
        """
        from datahub.metadata.urns import TagUrn
        from datahub.sdk.dataset import Dataset

        tags = [TagUrn(RESLOT_RESOLVED_TAG)]
        if existing_demand_tag:
            tags.append(TagUrn(existing_demand_tag))

        urn = str(sku_dataset_urn(tenant_guid, sku))
        owners, domain = self._merge_owners_and_domain(urn)

        try:
            dataset = Dataset(
                platform=SKU_PLATFORM,
                name=f"{tenant_guid}.{sku}",
                env="PROD",
                display_name=f"SKU: {sku} ({product_name})",
                description=(
                    f"Per-SKU entity for '{product_name}'. Tenant: {tenant_guid}"
                ),
                subtype="SKU",
                domain=domain,
                owners=owners,
                tags=tags,
            )
            self.client.entities.upsert(dataset)
        except Exception as exc:
            logger.warning("Failed to write reslot-resolved for SKU %s: %s", sku, exc)
            return OptimizationPublishResult(
                status="failed", error=f"{type(exc).__name__}: {exc}"
            )

        return OptimizationPublishResult(status="ok", tag_written=True)


# ---------------------------------------------------------------------------
# Markdown generator
# ---------------------------------------------------------------------------


def _rationale_markdown(
    *,
    sku: str,
    product_name: str,
    from_location_code: str,
    to_location_code: str,
    from_pick_path_cost: float,
    to_pick_path_cost: float,
    demand_tag: str | None,
    priority: str,
    reason: str,
    quantity: int,
    tenant_guid: uuid.UUID | str,
    task_guid: uuid.UUID | str,
) -> str:
    lines = [
        f"# Reslot recommendation — {sku}",
        "",
        f"**Product:** {product_name} (`{sku}`)",
        f"**Move:** `{from_location_code}` → `{to_location_code}`",
        f"**Quantity:** {quantity} units",
        f"**Priority:** {priority}",
        f"**Demand tag:** {demand_tag or 'none'}",
        f"**Pick-path-cost (from):** {from_pick_path_cost:.1f}",
        f"**Pick-path-cost (to):** {to_pick_path_cost:.1f}",
        "",
        "## Rationale",
        "",
        reason,
        "",
        "---",
        "",
        f"- Shuffle task: `{task_guid}`",
        f"- Tenant: `{tenant_guid}`",
        "- Produced by: **Warehouse Optimization Agent**",
        "",
        "This document is replaced if the same task is re-generated.",
    ]
    return "\n".join(lines)
