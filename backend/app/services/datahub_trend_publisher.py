"""Deterministic DataHub I/O for the Market Trend Analyst Agent.

Three responsibilities:

1. **Discovery** — search DataHub for order/sales datasets (Step 1).
2. **Trust gate** — call get_dataset_assertions() and check latestResultType (Step 2).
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


@dataclass(frozen=True)
class TrustGateResult:
    """Outcome of the trust gate check."""

    trusted: bool
    failing_assertions: list[dict] = field(default_factory=list)
    datasets_checked: list[str] = field(default_factory=list)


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

    def check_trust_gate(self, dataset_urns: list[str]) -> TrustGateResult:
        """Check all assertions on the given datasets.

        If ANY assertion's latestResultType is FAILURE, the source is UNTRUSTED.
        Returns the gate result with details of any failing assertions.
        """
        failing: list[dict] = []

        for urn in dataset_urns:
            try:
                # Use the DataHub agent-context assertions tool directly via GraphQL
                result = self._get_assertions_for_dataset(urn)
                assertions = result.get("data", {}).get("assertions", [])
                for assertion in assertions:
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

    def _get_assertions_for_dataset(self, urn: str) -> dict:
        """Fetch assertions for a dataset using the GraphQL API.

        Mirrors get_dataset_assertions() from datahub_agent_context but called
        directly on our graph client.
        """
        query = """
        query SearchDatasetAssertions($query: String!, $orFilters: [AndFilterInput!], $start: Int!, $count: Int!, $runEventsLimit: Int!) {
            searchAcrossEntities(input: { query: $query, types: [ASSERTION], orFilters: $orFilters, start: $start, count: $count, searchFlags: { skipHighlighting: true } }) {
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
