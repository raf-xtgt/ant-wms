"""Deterministic DataHub I/O for the Putaway Planner Agent.

Two responsibilities, kept in one module because they share the client and the
per-SKU entity identity:

1. **Read** — fetch the demand-classification tag on a product's per-SKU DataHub
   entity. Returns None (not an error) when the entity doesn't exist yet or has
   no tag — that just means Market Trend Analyst hasn't run for this SKU.

2. **Write** — upsert a rationale document on the same per-SKU entity after the
   suggestion is persisted to Postgres. Same deterministic-ID upsert pattern as
   Agent 1's findings document: same ID in → same URN out, so this naturally
   "clears and rewrites" (agent_specifications.md §4 step 6) rather than
   accumulating one document per suggestion.

Separation of concerns mirrors Agent 1:
- Agent reasoning (scoring + LLM narration) lives in `app/agents/putaway_planner/`
- Deterministic DataHub I/O lives here (injected into the service, faked in tests)
- Postgres persistence lives in the putaway task service
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

from app.agents.datahub_client import (
    ACTOR_PUTAWAY_PLANNER,
    DOMAIN_WAREHOUSE_OPS,
    OWNERSHIP_TYPE_AI_AGENT,
    SKU_PLATFORM,
    build_client,
    sku_dataset_urn,
)

if TYPE_CHECKING:
    from datahub.sdk.main_client import DataHubClient

logger = logging.getLogger(__name__)

# The three demand-classification tags the Putaway Planner reads.
DEMAND_TAGS = frozenset({"trending-up", "declining-demand", "stable-demand"})


@dataclass(frozen=True)
class PutawayPublishResult:
    """What the service records so a catalog failure is visible."""

    status: str
    document_urn: Optional[str] = None
    error: Optional[str] = None


def _document_id(tenant_guid: uuid.UUID | str, sku: str) -> str:
    """Deterministic document ID for a SKU's putaway rationale.

    Using (tenant, sku) rather than (tenant, task) means re-running the agent on
    the same SKU replaces the previous document rather than accumulating one per
    task — matching §4 step 6's "replace" language.
    """
    # Sanitise the SKU for use in a URN component (replace non-alphanum with dash)
    safe_sku = "".join(c if c.isalnum() else "-" for c in sku).strip("-").lower()
    return f"ant-wms-putaway-rationale-{tenant_guid}-{safe_sku}"


class DataHubPutawayPublisher:
    """Reads demand tags from and writes rationale documents to DataHub.

    The client is built lazily so importing this module never opens a connection.
    Tests inject a fake client.
    """

    def __init__(self, client: "DataHubClient | None" = None) -> None:
        self._client = client

    @property
    def client(self) -> "DataHubClient":
        if self._client is None:
            self._client = build_client()
        return self._client

    # -- Read: demand tag --------------------------------------------------

    def read_demand_tag(
        self, tenant_guid: uuid.UUID | str, sku: str
    ) -> str | None:
        """Read the demand-classification tag on this SKU's DataHub entity.

        Returns one of 'trending-up', 'declining-demand', 'stable-demand', or
        None if:
        - The per-SKU entity doesn't exist yet (Market Trend Analyst hasn't run)
        - The entity exists but has no demand tag
        - DataHub is unreachable (logged, treated as "no tag")
        """
        urn = str(sku_dataset_urn(tenant_guid, sku))
        try:
            entity = self.client._graph.get_tags(urn)
        except Exception as exc:
            # ItemNotFoundError or network failure — both mean "no tag available"
            logger.info(
                "No demand tag for SKU %s (tenant %s): %s", sku, tenant_guid, exc
            )
            return None

        if entity is None:
            return None

        # entity is a GlobalTagsClass with a list of TagAssociationClass
        for association in getattr(entity, "tags", []) or []:
            tag_urn = str(association.tag)
            # Tag URNs look like "urn:li:tag:trending-up"
            tag_name = tag_urn.rsplit(":", 1)[-1] if ":" in tag_urn else tag_urn
            if tag_name in DEMAND_TAGS:
                return tag_name

        return None

    # -- Write: rationale document -----------------------------------------

    def publish_rationale(
        self,
        *,
        tenant_guid: uuid.UUID | str,
        sku: str,
        product_name: str,
        location_code: str,
        confidence: float,
        rationale: str,
        pick_path_cost: float,
        demand_tag: str | None,
        consolidation: bool,
        task_guid: uuid.UUID | str,
    ) -> PutawayPublishResult:
        """Upsert a rationale document on the SKU's per-product DataHub entity.

        Idempotent: same (tenant, sku) always produces the same document URN, so
        re-running replaces rather than accumulates.
        """
        from datahub.sdk.document import Document

        sku_urn = str(sku_dataset_urn(tenant_guid, sku))
        doc_id = _document_id(tenant_guid, sku)

        text = _rationale_markdown(
            sku=sku,
            product_name=product_name,
            location_code=location_code,
            confidence=confidence,
            rationale=rationale,
            pick_path_cost=pick_path_cost,
            demand_tag=demand_tag,
            consolidation=consolidation,
            task_guid=task_guid,
            tenant_guid=tenant_guid,
        )

        try:
            self.client.entities.upsert(
                Document.create_document(
                    id=doc_id,
                    title=f"Putaway suggestion — {sku} → {location_code}",
                    text=text,
                    subtype="Reference",
                    related_assets=[sku_urn],
                    owners=[str(ACTOR_PUTAWAY_PLANNER)],
                )
            )
        except Exception as exc:
            logger.warning(
                "Failed to publish putaway rationale to DataHub for SKU %s: %s",
                sku,
                exc,
            )
            return PutawayPublishResult(
                status="failed", error=f"{type(exc).__name__}: {exc}"
            )

        document_urn = f"urn:li:document:{doc_id}"
        logger.info(
            "Published putaway rationale for SKU %s → %s (confidence %.2f)",
            sku,
            location_code,
            confidence,
        )
        return PutawayPublishResult(status="ok", document_urn=document_urn)


def _rationale_markdown(
    *,
    sku: str,
    product_name: str,
    location_code: str,
    confidence: float,
    rationale: str,
    pick_path_cost: float,
    demand_tag: str | None,
    consolidation: bool,
    task_guid: uuid.UUID | str,
    tenant_guid: uuid.UUID | str,
) -> str:
    """The narrative document that makes the suggestion inspectable in DataHub."""
    lines = [
        f"# Putaway suggestion — {sku}",
        "",
        f"**Product:** {product_name} (`{sku}`)",
        f"**Suggested location:** `{location_code}`",
        f"**Pick-path-cost:** {pick_path_cost:.1f} (Euclidean distance to nearest dispatch point)",
        f"**Confidence:** {confidence:.0%}",
        f"**Demand tag:** {demand_tag or 'none (not yet classified)'}",
        f"**Consolidation:** {'yes — existing stock at this location' if consolidation else 'no'}",
        "",
        "## Rationale",
        "",
        rationale,
        "",
        "---",
        "",
        f"- Tenant: `{tenant_guid}`",
        f"- Task: `{task_guid}`",
        f"- Produced by: **Putaway Planner Agent**",
        "",
        "This document is replaced each time the agent re-evaluates this SKU's "
        "placement. The suggestion does not change the task's status — a human "
        "must still confirm via the Assign Location action.",
    ]
    return "\n".join(lines)
