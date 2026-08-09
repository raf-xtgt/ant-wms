"""Deterministic DataHub I/O for the Market Trend Analyst Agent.

Three responsibilities:

1. **Discovery** — search DataHub for order/sales datasets (Step 1).
2. **Trust gate** — evaluate this tenant's order freshness against Postgres, report
   the result to DataHub, then read it back and check latestResultType (Step 2).
   The freshness assertion is created lazily, per tenant, on first check — there is
   no scheduler and no bootstrap-seeded canned result.
3. **Tag write** — clear existing demand tags on a per-SKU entity, then apply the
   new one (Step 4a).
4. **Document write** — upsert a rationale document per SKU, same deterministic-ID
   pattern as Putaway Planner (Step 4b).
5. **Decline document** — when the trust gate fires, write ONE document to the
   failing dataset explaining the decline (Step 2 untrusted path).

Mirrors datahub_putaway_publisher.py's structure:
- Agent reasoning lives in app/agents/market_trend_analyst/
- Deterministic DataHub I/O lives here
- Postgres persistence lives in market_trend_analyst_service.py
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Optional

from app.agents.datahub_client import (
    ACTOR_TREND_ANALYST,
    DOMAIN_DEMAND,
    OWNERSHIP_TYPE_AI_AGENT,
    SKU_PLATFORM,
    build_client,
    dataset_urn,
    sku_dataset_urn,
)

if TYPE_CHECKING:
    from datahub.sdk.main_client import DataHubClient

logger = logging.getLogger(__name__)

# The three demand-classification tags (same set as Putaway Publisher reads).
DEMAND_TAGS = frozenset({"trending-up", "declining-demand", "stable-demand"})

# DataHub dataset URNs for order tables — used in discovery and trust gate.
ORDER_DATASET_URN = str(dataset_urn("app_nwms_order"))
ORDER_ITEM_DATASET_URN = str(dataset_urn("app_nwms_order_item"))

# ---------------------------------------------------------------------------
# Order-freshness assertion — one per tenant, created lazily
# ---------------------------------------------------------------------------
#
# DataHub assertions attach to a *dataset*, and app_nwms_order is shared by every
# tenant. So tenant isolation cannot come from the attachment point — it has to
# come from the assertion's identity, and from the reader skipping the ones that
# aren't its own. Hence the id prefix: every freshness assertion this app writes
# starts with it, so the dataset-wide scan in check_trust_gate() can filter them
# all out and let the tenant's own direct lookup be the only voice on freshness.
#
# The prefix also matches the legacy pre-tenant URN
# (urn:li:assertion:ant-wms-order-freshness, created by the now-removed bootstrap
# Phase 2H), which means an already-deployed instance still carrying that stale
# FAILURE is neutralised rather than gating every tenant forever.
FRESHNESS_ASSERTION_ID_PREFIX = "ant-wms-order-freshness"
FRESHNESS_ASSERTION_URN_PREFIX = f"urn:li:assertion:{FRESHNESS_ASSERTION_ID_PREFIX}"

# The window itself. The SDK's lookback_interval validator rejects a real
# timedelta — it only accepts a humanfriendly string — so both forms are kept:
# the label goes to DataHub, the timedelta does our own comparison.
FRESHNESS_LOOKBACK_LABEL = "6h"
FRESHNESS_LOOKBACK = timedelta(hours=6)
FRESHNESS_LAST_MODIFIED_FIELD = "order_date"

# Reporting a result and reading it back in the same request races DataHub's
# run-event index (~1s refresh). Poll rather than sleep-and-hope.
_FRESHNESS_POLL_ATTEMPTS = 5
_FRESHNESS_POLL_DELAY_S = 0.6


def tenant_freshness_assertion_id(tenant_guid: uuid.UUID | str) -> str:
    """Deterministic assertion id for one tenant's order-freshness check."""
    return f"{FRESHNESS_ASSERTION_ID_PREFIX}-{tenant_guid}"


def tenant_freshness_assertion_urn(tenant_guid: uuid.UUID | str) -> str:
    """Deterministic assertion URN for one tenant's order-freshness check."""
    return f"urn:li:assertion:{tenant_freshness_assertion_id(tenant_guid)}"


@dataclass(frozen=True)
class TrustGateResult:
    """Outcome of the trust gate check."""

    trusted: bool
    failing_assertions: list[dict] = field(default_factory=list)
    datasets_checked: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class FreshnessEvalResult:
    """One lazy evaluation of a tenant's order freshness, as reported to DataHub."""

    assertion_urn: str
    is_fresh: bool
    reported_type: str  # "SUCCESS" | "FAILURE"
    reason: str
    latest_order_date: Optional[datetime] = None
    reported_at_ms: Optional[int] = None
    error: Optional[str] = None


@dataclass(frozen=True)
class TrendPublishResult:
    """What the service records for one SKU's DataHub write."""

    status: str  # "ok" | "failed"
    tag_written: Optional[str] = None
    document_urn: Optional[str] = None
    error: Optional[str] = None


@dataclass(frozen=True)
class DeclinePublishResult:
    """What the service records for the decline-document write."""

    status: str  # "ok" | "failed"
    document_urn: Optional[str] = None
    error: Optional[str] = None


def _rationale_document_id(tenant_guid: uuid.UUID | str, sku: str) -> str:
    """Deterministic document ID for a SKU's trend-analyst rationale.

    Same (tenant, sku) → same document, so re-running replaces rather than
    accumulates — matching the Putaway Planner's pattern.
    """
    safe_sku = "".join(c if c.isalnum() else "-" for c in sku).strip("-").lower()
    return f"ant-wms-trend-rationale-{tenant_guid}-{safe_sku}"


def _decline_document_id(tenant_guid: uuid.UUID | str) -> str:
    """Deterministic document ID for a cycle-decline notice.

    One per tenant — so re-running the agent when still untrusted replaces the
    previous decline notice rather than accumulating one per failed attempt.
    """
    return f"ant-wms-trend-decline-{tenant_guid}"


class DataHubTrendPublisher:
    """Deterministic DataHub I/O for the Market Trend Analyst.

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
    # Step 1: Discovery — search for order/sales datasets
    # ------------------------------------------------------------------

    def discover_datasets(self) -> list[dict]:
        """Search DataHub for order/sales datasets.

        Returns a list of {urn, name} dicts for the datasets found.
        This is a real search call (not a hardcoded lookup) so it serves as
        inspectable evidence of dynamic discovery, even though our catalog is
        small and predictable.
        """
        results: list[dict] = []
        try:
            search_results = self.client._graph.get_search_results(
                start=0, count=10, entity="dataset"
            )
            entities = search_results.get("entities", [])
            for entity in entities:
                urn = entity.get("entity", "")
                # Filter for order-related datasets by examining the URN
                if "order" in urn.lower() or "sales" in urn.lower():
                    results.append({"urn": urn, "name": urn.split(",")[1] if "," in urn else urn})
        except Exception as exc:
            logger.warning("DataHub discovery search failed: %s", exc)
            # Fallback to known URNs — the search is for evidence/auditability,
            # not for correctness in our own catalog.
            results = [
                {"urn": ORDER_DATASET_URN, "name": "app_nwms_order"},
                {"urn": ORDER_ITEM_DATASET_URN, "name": "app_nwms_order_item"},
            ]

        # Always ensure our known datasets are in the result set
        known_urns = {ORDER_DATASET_URN, ORDER_ITEM_DATASET_URN}
        found_urns = {r["urn"] for r in results}
        for urn in known_urns - found_urns:
            name = urn.split(",")[1] if "," in urn else urn
            results.append({"urn": urn, "name": name})

        return results

    # ------------------------------------------------------------------
    # Step 2: Trust gate — check assertions on discovered datasets
    # ------------------------------------------------------------------

    def check_trust_gate(
        self,
        dataset_urns: list[str],
        tenant_guid: uuid.UUID | str | None = None,
        latest_order_date: Optional[datetime] = None,
    ) -> TrustGateResult:
        """Check all assertions on the given datasets.

        If ANY assertion's latestResultType is FAILURE, the source is UNTRUSTED.
        Returns the gate result with details of any failing assertions.

        When `tenant_guid` is given, the tenant's own order-freshness assertion is
        evaluated *first*: `latest_order_date` (the newest order_date in Postgres
        for this tenant, read by the caller because this method is sync) is compared
        against the 6h window, the verdict is reported to DataHub, and the gate then
        reads that freshly written result back. That makes the gate self-updating on
        every real cycle run with no scheduler behind it.

        Omitting `tenant_guid` keeps the pre-tenant behaviour: dataset scan only.
        """
        failing: list[dict] = []

        if tenant_guid is not None:
            failing.extend(self._check_tenant_freshness(tenant_guid, latest_order_date))

        for urn in dataset_urns:
            try:
                # Use the DataHub agent-context assertions tool directly via GraphQL
                result = self._get_assertions_for_dataset(urn)
                assertions = result.get("data", {}).get("assertions", [])
                for assertion in assertions:
                    # Every freshness assertion this app writes — any tenant's, plus
                    # the legacy global one — is handled by the direct lookup above.
                    # Letting them through here is what would leak tenant A's stale
                    # orders into tenant B's gate, since they all hang off the same
                    # shared app_nwms_order dataset.
                    if str(assertion.get("urn", "")).startswith(
                        FRESHNESS_ASSERTION_URN_PREFIX
                    ):
                        continue
                    latest = assertion.get("latestResultType")
                    if latest == "FAILURE":
                        failing.append({
                            "assertion_urn": assertion.get("urn", "unknown"),
                            "type": assertion.get("type", "unknown"),
                            "description": assertion.get("description"),
                            "dataset_urn": urn,
                        })
            except Exception as exc:
                logger.warning(
                    "Failed to check assertions on %s: %s — treating as untrusted",
                    urn,
                    exc,
                )
                failing.append({
                    "assertion_urn": "check_failed",
                    "type": "ERROR",
                    "description": f"Could not reach DataHub to check assertions: {exc}",
                    "dataset_urn": urn,
                })

        return TrustGateResult(
            trusted=len(failing) == 0,
            failing_assertions=failing,
            datasets_checked=dataset_urns,
        )

    # ------------------------------------------------------------------
    # Step 2a: Lazy freshness evaluation — compute, report, read back
    # ------------------------------------------------------------------

    def _check_tenant_freshness(
        self,
        tenant_guid: uuid.UUID | str,
        latest_order_date: Optional[datetime],
    ) -> list[dict]:
        """Evaluate + report + read back this tenant's freshness assertion.

        Returns a (possibly empty) list of failing-assertion dicts to fold into
        the trust gate result.
        """
        evaluation = self.evaluate_and_report_freshness(tenant_guid, latest_order_date)

        if evaluation.error is not None:
            # Could not create the assertion or record the result. The gate is
            # fail-closed everywhere else; be fail-closed here too rather than
            # letting an unreachable DataHub read as "trusted".
            return [{
                "assertion_urn": evaluation.assertion_urn,
                "type": "FRESHNESS",
                "description": (
                    f"Could not evaluate order freshness against DataHub: "
                    f"{evaluation.error}"
                ),
                "dataset_urn": ORDER_DATASET_URN,
            }]

        recorded = self._await_reported_result(
            evaluation.assertion_urn, evaluation.reported_at_ms
        )
        # The read-back is what makes DataHub — not our local arithmetic — the
        # thing the gate actually consults. If the index never caught up, fall
        # back to the verdict we just wrote rather than guessing.
        verdict = (
            recorded.get("result_type")
            if recorded and recorded.get("result_type")
            else evaluation.reported_type
        )

        if verdict != "FAILURE":
            return []

        return [{
            "assertion_urn": evaluation.assertion_urn,
            "type": "FRESHNESS",
            "description": evaluation.reason,
            "dataset_urn": ORDER_DATASET_URN,
        }]

    def ensure_tenant_freshness_assertion(self, tenant_guid: uuid.UUID | str) -> str:
        """Create this tenant's order-freshness assertion if it does not exist yet.

        Lazy rather than created at tenant signup, so the assertion comes into
        being the first time something actually asks about freshness. Returns the
        assertion URN either way.
        """
        from datahub.api.entities.assertion.freshness_assertion import (
            FixedIntervalFreshnessAssertion,
        )
        from datahub.emitter.mcp import MetadataChangeProposalWrapper

        assertion_id = tenant_freshness_assertion_id(tenant_guid)
        assertion_urn = tenant_freshness_assertion_urn(tenant_guid)
        graph = self.client._graph

        try:
            already_exists = graph.exists(assertion_urn)
        except Exception as exc:
            # graph.exists() re-raises rather than returning False. Re-emitting the
            # info aspect is idempotent, so an unknown answer is safe to treat as
            # "missing" — worst case we overwrite the aspect with itself.
            logger.debug("exists(%s) failed: %s — will (re)emit", assertion_urn, exc)
            already_exists = False

        if already_exists:
            return assertion_urn

        assertion = FixedIntervalFreshnessAssertion(
            type="freshness",
            id=assertion_id,
            entity=ORDER_DATASET_URN,
            lookback_interval=FRESHNESS_LOOKBACK_LABEL,
            last_modified_field=FRESHNESS_LAST_MODIFIED_FIELD,
            description=(
                f"app_nwms_order must have received a new order within the last "
                f"{FRESHNESS_LOOKBACK_LABEL} for tenant {tenant_guid}. The Market "
                "Trend Analyst evaluates this against Postgres and records the result "
                "here before trusting the sales velocity it computes from this table; "
                "a failing result means the cycle declines rather than proceeding as "
                "though the data were fine."
            ),
        )
        graph.emit_mcp(
            MetadataChangeProposalWrapper(
                entityUrn=assertion_urn,
                aspect=assertion.get_assertion_info_aspect(),
            )
        )
        logger.info("Created freshness assertion %s", assertion_urn)
        return assertion_urn

    def evaluate_and_report_freshness(
        self,
        tenant_guid: uuid.UUID | str,
        latest_order_date: Optional[datetime],
    ) -> FreshnessEvalResult:
        """Compare the tenant's newest order against the 6h window and report it.

        Always writes a result — this runs only when a human triggers a cycle, so
        there is nothing to gain from detecting "did the verdict change" first, and
        an unconditional write keeps the history honest about every time we looked.
        """
        # app_nwms_order.order_date is TIMESTAMP WITHOUT TIME ZONE, so the cutoff
        # has to be naive too — the same trap documented in
        # MarketTrendAnalystService.query_velocity().
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        cutoff = now - FRESHNESS_LOOKBACK

        latest = latest_order_date
        if latest is not None and latest.tzinfo is not None:
            latest = latest.astimezone(timezone.utc).replace(tzinfo=None)

        if latest is None:
            is_fresh = False
            reason = (
                "no orders exist for this tenant, so there is nothing within the "
                f"{FRESHNESS_LOOKBACK_LABEL} freshness window"
            )
        elif latest >= cutoff:
            is_fresh = True
            reason = (
                f"most recent order_date {latest.isoformat()} is within the "
                f"{FRESHNESS_LOOKBACK_LABEL} freshness window"
            )
        else:
            is_fresh = False
            reason = (
                f"most recent order_date {latest.isoformat()} is older than the "
                f"{FRESHNESS_LOOKBACK_LABEL} freshness window (cutoff "
                f"{cutoff.isoformat()})"
            )

        reported_type = "SUCCESS" if is_fresh else "FAILURE"
        assertion_urn = tenant_freshness_assertion_urn(tenant_guid)

        try:
            assertion_urn = self.ensure_tenant_freshness_assertion(tenant_guid)
            now_ms = int(time.time() * 1000)
            self.client._graph.report_assertion_result(
                urn=assertion_urn,
                timestamp_millis=now_ms,
                type=reported_type,
                # StringMapEntryInput list, not a flat map — see the SDK signature.
                properties=[
                    {"key": "reason", "value": reason},
                    {"key": "lookback", "value": FRESHNESS_LOOKBACK_LABEL},
                    {"key": "tenant_guid", "value": str(tenant_guid)},
                    {
                        "key": "latest_order_date",
                        "value": latest.isoformat() if latest else "none",
                    },
                    {"key": "evaluated_by", "value": "market-trend-analyst-trust-gate"},
                ],
            )
        except Exception as exc:
            logger.warning(
                "Failed to report freshness result for %s: %s", assertion_urn, exc
            )
            return FreshnessEvalResult(
                assertion_urn=assertion_urn,
                is_fresh=is_fresh,
                reported_type=reported_type,
                reason=reason,
                latest_order_date=latest,
                error=f"{type(exc).__name__}: {exc}",
            )

        logger.info(
            "Freshness for tenant %s: %s — %s", tenant_guid, reported_type, reason
        )
        return FreshnessEvalResult(
            assertion_urn=assertion_urn,
            is_fresh=is_fresh,
            reported_type=reported_type,
            reason=reason,
            latest_order_date=latest,
            reported_at_ms=now_ms,
        )

    def _await_reported_result(
        self, assertion_urn: str, expect_after_ms: Optional[int]
    ) -> Optional[dict]:
        """Read the assertion back, waiting for the result we just wrote to land.

        DataHub's run-event index refreshes asynchronously, so a read issued
        immediately after the write can still return the previous verdict. Poll
        until the newest run event is at least as new as ours, then return it.
        """
        latest: Optional[dict] = None

        for attempt in range(_FRESHNESS_POLL_ATTEMPTS):
            latest = self._get_assertion_latest_run_event(assertion_urn)
            if latest is None:
                pass
            elif expect_after_ms is None:
                return latest
            elif (latest.get("timestamp_ms") or 0) >= expect_after_ms:
                return latest

            if attempt < _FRESHNESS_POLL_ATTEMPTS - 1 and _FRESHNESS_POLL_DELAY_S:
                time.sleep(_FRESHNESS_POLL_DELAY_S)

        logger.warning(
            "Freshness result written at %s never surfaced on %s after %d attempts "
            "— falling back to the locally computed verdict",
            expect_after_ms,
            assertion_urn,
            _FRESHNESS_POLL_ATTEMPTS,
        )
        return None

    def _get_assertion_latest_run_event(self, assertion_urn: str) -> Optional[dict]:
        """Fetch one assertion's newest COMPLETE run event by URN.

        Deliberately an entity lookup (`assertion(urn:)`) rather than a search —
        searchAcrossEntities would put the entity-search index between us and a
        result we wrote milliseconds ago.
        """
        query = """
        query GetAssertionLatestResult($urn: String!) {
            assertion(urn: $urn) {
                urn
                info { type description }
                runEvents(status: COMPLETE, limit: 1) {
                    runEvents {
                        timestampMillis
                        result { type }
                    }
                }
            }
        }
        """
        try:
            raw = self.client._graph.execute_graphql(
                query=query, variables={"urn": assertion_urn}
            )
        except Exception as exc:
            logger.warning("Failed to read assertion %s: %s", assertion_urn, exc)
            return None

        assertion = (raw or {}).get("assertion") or {}
        if not assertion.get("urn"):
            return None

        events = ((assertion.get("runEvents") or {}).get("runEvents")) or []
        if not events:
            return {"urn": assertion["urn"], "result_type": None, "timestamp_ms": None}

        newest = events[0]
        return {
            "urn": assertion["urn"],
            "result_type": (newest.get("result") or {}).get("type"),
            "timestamp_ms": newest.get("timestampMillis"),
        }

    def _get_assertions_for_dataset(self, urn: str) -> dict:
        """Fetch assertions for a dataset using the GraphQL API.

        Mirrors get_dataset_assertions() from datahub_agent_context but called
        directly on our graph client.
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
            "runEventsLimit": 1,
        }
        raw = self.client._graph.execute_graphql(query=query, variables=variables)
        search_result = raw.get("searchAcrossEntities", {})
        search_results = search_result.get("searchResults", [])

        assertions = []
        for sr in search_results:
            entity = sr.get("entity", {})
            if not entity.get("urn"):
                continue
            info = entity.get("info", {}) or {}
            run_events = entity.get("runEvents", {}) or {}
            events = run_events.get("runEvents", []) or []
            latest_result = events[0].get("result", {}) if events else {}

            assertions.append({
                "urn": entity["urn"],
                "type": info.get("type"),
                "description": info.get("description"),
                "latestResultType": latest_result.get("type"),
            })

        return {"data": {"assertions": assertions}}

    # ------------------------------------------------------------------
    # Step 2 (untrusted path): Write decline document
    # ------------------------------------------------------------------

    def publish_decline(
        self,
        *,
        tenant_guid: uuid.UUID | str,
        failing_assertions: list[dict],
        skus_considered: int,
        dataset_urns: list[str],
    ) -> DeclinePublishResult:
        """Write a decline document to the first failing dataset's entity.

        This makes the "visibly declines" behavior inspectable in DataHub.
        """
        from datahub.sdk.document import Document

        doc_id = _decline_document_id(tenant_guid)
        target_urn = dataset_urns[0] if dataset_urns else ORDER_DATASET_URN

        text = _decline_markdown(
            tenant_guid=tenant_guid,
            failing_assertions=failing_assertions,
            skus_considered=skus_considered,
        )

        try:
            self.client.entities.upsert(
                Document.create_document(
                    id=doc_id,
                    title="Market Trend Analyst — cycle declined (untrusted source)",
                    text=text,
                    subtype="Reference",
                    related_assets=[target_urn],
                    owners=[str(ACTOR_TREND_ANALYST)],
                )
            )
        except Exception as exc:
            logger.warning("Failed to publish decline document: %s", exc)
            return DeclinePublishResult(
                status="failed", error=f"{type(exc).__name__}: {exc}"
            )

        document_urn = f"urn:li:document:{doc_id}"
        logger.info("Published decline document for tenant %s: %s", tenant_guid, document_urn)
        return DeclinePublishResult(status="ok", document_urn=document_urn)

    # ------------------------------------------------------------------
    # Step 4a: Tag write — clear existing demand tags, apply new one
    # ------------------------------------------------------------------

    def write_demand_tag(
        self,
        *,
        tenant_guid: uuid.UUID | str,
        sku: str,
        product_name: str,
        new_tag: str,
    ) -> TrendPublishResult:
        """Clear any existing demand tag on this SKU entity, then apply the new one.

        Creates the per-SKU entity if it doesn't exist yet (upsert semantics).
        """
        from datahub.metadata.urns import TagUrn
        from datahub.sdk.dataset import Dataset

        urn = sku_dataset_urn(tenant_guid, sku)

        try:
            # Build the entity with only the new tag — the upsert replaces the
            # tags aspect entirely, so this is effectively clear+write in one call.
            dataset = Dataset(
                platform=SKU_PLATFORM,
                name=f"{tenant_guid}.{sku}",
                env="PROD",
                display_name=f"SKU: {sku} ({product_name})",
                description=(
                    f"Per-SKU demand-classification entity for '{product_name}'. "
                    f"Tenant: {tenant_guid}"
                ),
                subtype="SKU",
                domain=DOMAIN_DEMAND,
                owners=[(ACTOR_TREND_ANALYST, OWNERSHIP_TYPE_AI_AGENT)],
                tags=[TagUrn(new_tag)],
            )
            self.client.entities.upsert(dataset)
        except Exception as exc:
            logger.warning(
                "Failed to write demand tag '%s' for SKU %s: %s", new_tag, sku, exc
            )
            return TrendPublishResult(
                status="failed", tag_written=None, error=f"{type(exc).__name__}: {exc}"
            )

        logger.info("Tagged SKU %s with '%s' (tenant %s)", sku, new_tag, tenant_guid)
        return TrendPublishResult(status="ok", tag_written=new_tag)

    # ------------------------------------------------------------------
    # Step 9: Lineage write — source data -> classified SKU entity
    # ------------------------------------------------------------------

    def write_lineage_edge(
        self, tenant_guid: uuid.UUID | str, sku: str
    ) -> TrendPublishResult:
        """Write a lineage edge from app_nwms_order/app_nwms_order_item to the
        SKU's per-product entity (agent_specifications.md §5 step 9).

        This is what gives the Warehouse Optimization Agent's staleness check
        (§6 step 2) a real edge to walk. Uses a raw MCP emission rather than
        `client.lineage.add_lineage()`: that convenience method has no
        parameter for the audit timestamp and always writes `auditStamp.time=0`
        (verified against the live SDK) — useless for a check that depends on
        comparing this edge's write time against an assertion's failure time.
        """
        from datahub.emitter.mcp import MetadataChangeProposalWrapper
        from datahub.metadata.schema_classes import (
            AuditStampClass,
            DatasetLineageTypeClass,
            UpstreamClass,
            UpstreamLineageClass,
        )

        sku_urn = str(sku_dataset_urn(tenant_guid, sku))
        now_ms = int(time.time() * 1000)
        audit_stamp = AuditStampClass(time=now_ms, actor=str(ACTOR_TREND_ANALYST))

        try:
            self.client._graph.emit_mcp(
                MetadataChangeProposalWrapper(
                    entityUrn=sku_urn,
                    aspect=UpstreamLineageClass(
                        upstreams=[
                            UpstreamClass(
                                dataset=ORDER_DATASET_URN,
                                type=DatasetLineageTypeClass.TRANSFORMED,
                                auditStamp=audit_stamp,
                            ),
                            UpstreamClass(
                                dataset=ORDER_ITEM_DATASET_URN,
                                type=DatasetLineageTypeClass.TRANSFORMED,
                                auditStamp=audit_stamp,
                            ),
                        ]
                    ),
                )
            )
        except Exception as exc:
            logger.warning(
                "Failed to write lineage edge for SKU %s: %s", sku, exc
            )
            return TrendPublishResult(
                status="failed", error=f"{type(exc).__name__}: {exc}"
            )

        logger.info(
            "Wrote lineage edge for SKU %s (tenant %s) at %dms", sku, tenant_guid, now_ms
        )
        return TrendPublishResult(status="ok")

    # ------------------------------------------------------------------
    # Step 4b: Document write — rationale per SKU
    # ------------------------------------------------------------------

    def publish_rationale(
        self,
        *,
        tenant_guid: uuid.UUID | str,
        sku: str,
        product_name: str,
        classification: str,
        rationale: str,
        current_velocity: int,
        prior_velocity: int,
        category: str | None,
        category_blurb: str | None,
    ) -> TrendPublishResult:
        """Upsert a rationale document on the SKU's per-product DataHub entity.

        Deterministic ID: same (tenant, sku) always → same document URN.
        """
        from datahub.sdk.document import Document

        sku_urn = str(sku_dataset_urn(tenant_guid, sku))
        doc_id = _rationale_document_id(tenant_guid, sku)

        text = _rationale_markdown(
            sku=sku,
            product_name=product_name,
            classification=classification,
            rationale=rationale,
            current_velocity=current_velocity,
            prior_velocity=prior_velocity,
            category=category,
            category_blurb=category_blurb,
            tenant_guid=tenant_guid,
        )

        try:
            self.client.entities.upsert(
                Document.create_document(
                    id=doc_id,
                    title=f"Demand classification — {sku}: {classification}",
                    text=text,
                    subtype="Reference",
                    related_assets=[sku_urn],
                    owners=[str(ACTOR_TREND_ANALYST)],
                )
            )
        except Exception as exc:
            logger.warning(
                "Failed to publish trend rationale for SKU %s: %s", sku, exc
            )
            return TrendPublishResult(
                status="failed",
                tag_written=classification,
                error=f"{type(exc).__name__}: {exc}",
            )

        document_urn = f"urn:li:document:{doc_id}"
        logger.info(
            "Published trend rationale for SKU %s → %s", sku, classification
        )
        return TrendPublishResult(
            status="ok", tag_written=classification, document_urn=document_urn
        )


# ---------------------------------------------------------------------------
# Markdown generators
# ---------------------------------------------------------------------------


def _decline_markdown(
    *,
    tenant_guid: uuid.UUID | str,
    failing_assertions: list[dict],
    skus_considered: int,
) -> str:
    lines = [
        "# Market Trend Analyst — cycle declined",
        "",
        "The Market Trend Analyst declined to classify demand this cycle because "
        "the source data failed its trust gate.",
        "",
        "## Failing assertions",
        "",
    ]
    for fa in failing_assertions:
        lines.append(
            f"- **{fa.get('type', 'unknown')}** on `{fa.get('dataset_urn', '?')}`: "
            f"{fa.get('description') or fa.get('assertion_urn', '?')}"
        )
    lines.extend([
        "",
        "## Impact",
        "",
        f"- SKUs that would have been considered: {skus_considered}",
        "- Existing demand tags are **preserved** (not cleared) — whatever a prior "
        "trusted cycle wrote remains in effect until the source data passes its "
        "assertions again.",
        "",
        "---",
        "",
        f"- Tenant: `{tenant_guid}`",
        "- Produced by: **Market Trend Analyst Agent**",
    ])
    return "\n".join(lines)


def _rationale_markdown(
    *,
    sku: str,
    product_name: str,
    classification: str,
    rationale: str,
    current_velocity: int,
    prior_velocity: int,
    category: str | None,
    category_blurb: str | None,
    tenant_guid: uuid.UUID | str,
) -> str:
    delta = current_velocity - prior_velocity
    pct = (
        f"{(delta / prior_velocity * 100):.0f}%"
        if prior_velocity > 0
        else "∞" if delta > 0 else "0%"
    )

    lines = [
        f"# Demand classification — {sku}",
        "",
        f"**Product:** {product_name} (`{sku}`)",
        f"**Classification:** `{classification}`",
        f"**Velocity (current 30d):** {current_velocity} units picked",
        f"**Velocity (prior 30d):** {prior_velocity} units picked",
        f"**Change:** {'+' if delta >= 0 else ''}{delta} ({pct})",
    ]
    if category:
        lines.append(f"**Category:** {category}")
    if category_blurb:
        lines.append(f"**External signal:** {category_blurb}")
    lines.extend([
        "",
        "## Rationale",
        "",
        rationale,
        "",
        "---",
        "",
        f"- Tenant: `{tenant_guid}`",
        "- Produced by: **Market Trend Analyst Agent**",
        "",
        "This document is replaced each time the agent re-classifies this SKU.",
    ])
    return "\n".join(lines)
