"""Deterministic DataHub I/O for PO-vs-GRN 2-way matching (agent_specifications.md §9).

Two writes per processed GRN line:

1. **Tag** — `po-quantity-variance` / `po-receiving-exception` **added** to the
   product's per-SKU entity, alongside whatever demand or reslot tag is already
   there. A matched line gets no tag: nothing went wrong, and a tag meaning
   "this was fine" would make the two that mean "look at this" harder to spot.
2. **Lineage** — an item-level edge, PO line → GRN line, with a real audit
   timestamp.

Both write patterns are lifted from already-shipped publishers rather than
reinvented, for reasons that cost this project real bugs the first time round:

* `_merge_owners_and_domain()` mirrors `DataHubOptimizationPublisher`'s. The
  per-SKU entity is shared with Market Trend Analyst and Warehouse Optimization,
  and `Dataset(...)` + `entities.upsert()` sets an entity's *full* desired state
  — so reconstructing it with only this writer's owner silently erases theirs.
* `write_match_lineage()` emits a raw `MetadataChangeProposalWrapper` with an
  explicit `AuditStampClass`, mirroring `DataHubTrendPublisher.write_lineage_edge()`.
  `client.lineage.add_lineage()` has no timestamp parameter and always writes
  `auditStamp.time=0` — found and fixed twice already here (Log-5, Log-6). §9's
  definition of done requires a non-zero stamp, so this is load-bearing.

Ownership is `TECHNICAL_OWNER`, never `OWNERSHIP_TYPE_AI_AGENT`: no LLM is
involved in what this asserts, and the custom AI Agent type exists precisely to
keep that distinction legible (§1.5).
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from app.agents.datahub_client import (
    ACTOR_PROCUREMENT,
    DOMAIN_PROCUREMENT,
    ENV,
    SKU_PLATFORM,
    build_client,
    grn_item_dataset_urn,
    purchase_order_item_dataset_urn,
    sku_dataset_urn,
)

if TYPE_CHECKING:
    from datahub.sdk.main_client import DataHubClient

logger = logging.getLogger(__name__)

# Tags this publisher writes (agent_specifications.md §1.4, last two rows).
QUANTITY_VARIANCE_TAG = "po-quantity-variance"
RECEIVING_EXCEPTION_TAG = "po-receiving-exception"

# match_status -> tag. "matched" is deliberately absent: a clean line gets no tag.
MATCH_STATUS_TAGS: dict[str, str] = {
    "quantity_variance": QUANTITY_VARIANCE_TAG,
    "receiving_exception": RECEIVING_EXCEPTION_TAG,
}


@dataclass(frozen=True)
class ProcurementPublishResult:
    """What the service records for one GRN line's DataHub writes."""

    status: str  # "ok" | "failed"
    tag_written: bool = False
    tag_name: Optional[str] = None
    lineage_written: bool = False
    error: Optional[str] = None


class DataHubProcurementPublisher:
    """Deterministic DataHub I/O for procurement matching.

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
    # Shared: merge with whatever another writer already put on this entity
    # ------------------------------------------------------------------

    def _merge_owners_and_domain(self, urn: str) -> tuple[list[tuple[str, str]], str]:
        """Read this SKU entity's current owners/domain and merge this writer
        into them, rather than replacing them.

        Same reasoning as `DataHubOptimizationPublisher._merge_owners_and_domain`:
        Market Trend Analyst and the Warehouse Optimization Agent both own this
        same per-SKU entity, and an upsert sets full desired state. Without this
        merge every variance tag would quietly delete their ownership claims.

        The domain default differs from that publisher's on purpose — an entity
        this code touches first belongs to Procurement — but an existing domain
        always wins, so a SKU already filed under Inventory or Demand stays there.
        """
        from datahub.metadata.schema_classes import DomainsClass, OwnershipClass

        owners: list[tuple[str, str]] = []
        domain = DOMAIN_PROCUREMENT
        try:
            existing_ownership = self.client._graph.get_aspect(
                entity_urn=urn, aspect_type=OwnershipClass
            )
            if existing_ownership:
                for owner in existing_ownership.owners:
                    owner_urn = str(owner.owner)
                    type_urn = str(owner.typeUrn or owner.type)
                    if owner_urn != str(ACTOR_PROCUREMENT):
                        owners.append((owner_urn, type_urn))

            existing_domains = self.client._graph.get_aspect(
                entity_urn=urn, aspect_type=DomainsClass
            )
            if existing_domains and existing_domains.domains:
                domain = existing_domains.domains[0]
        except Exception as exc:
            logger.debug("Could not read existing owners/domain for %s: %s", urn, exc)

        from datahub.metadata.schema_classes import OwnershipTypeClass

        owners.append((str(ACTOR_PROCUREMENT), OwnershipTypeClass.TECHNICAL_OWNER))
        return owners, domain

    def _merge_tags(self, urn: str, new_tag: str) -> list[str]:
        """Read the entity's current tags and append this one.

        Generalizes `write_reslot_candidate_tag`'s approach: that method takes the
        one tag it knows about as a parameter, which works because its caller has
        already read the demand tag. Here the entity may be carrying a demand tag
        *and* a reslot tag *and* a prior variance tag, and none of them are this
        code's business — so the existing list is read wholesale and added to.

        Returns tag names (not URNs); the caller wraps them.
        """
        tags: list[str] = []
        try:
            existing = self.client._graph.get_tags(entity_urn=urn)
            for assoc in getattr(existing, "tags", []) or []:
                tag_urn = str(getattr(assoc, "tag", ""))
                tag_name = tag_urn.split(":")[-1] if ":" in tag_urn else tag_urn
                if tag_name and tag_name not in tags:
                    tags.append(tag_name)
        except Exception as exc:
            logger.debug("Could not read existing tags for %s: %s", urn, exc)

        if new_tag not in tags:
            tags.append(new_tag)
        return tags

    # ------------------------------------------------------------------
    # Write: match-outcome tag on the per-SKU entity (ADD, don't replace)
    # ------------------------------------------------------------------

    def write_match_tag(
        self,
        *,
        tenant_guid: uuid.UUID | str,
        sku: str,
        product_name: str,
        match_status: str,
    ) -> ProcurementPublishResult:
        """Add the match-outcome tag to the SKU entity, keeping its existing tags.

        A `matched` line is a no-op that reports ok — the caller does not have to
        branch on outcome before calling this.
        """
        from datahub.metadata.urns import TagUrn
        from datahub.sdk.dataset import Dataset

        tag_name = MATCH_STATUS_TAGS.get(match_status)
        if tag_name is None:
            return ProcurementPublishResult(status="ok", tag_written=False)

        urn = str(sku_dataset_urn(tenant_guid, sku))
        owners, domain = self._merge_owners_and_domain(urn)
        tag_names = self._merge_tags(urn, tag_name)

        try:
            dataset = Dataset(
                platform=SKU_PLATFORM,
                name=f"{tenant_guid}.{sku}",
                env=ENV,
                display_name=f"SKU: {sku} ({product_name})",
                description=f"Per-SKU entity for '{product_name}'. Tenant: {tenant_guid}",
                subtype="SKU",
                domain=domain,
                owners=owners,
                tags=[TagUrn(name) for name in tag_names],
            )
            self.client.entities.upsert(dataset)
        except Exception as exc:
            logger.warning("Failed to write %s tag for SKU %s: %s", tag_name, sku, exc)
            return ProcurementPublishResult(
                status="failed", error=f"{type(exc).__name__}: {exc}"
            )

        return ProcurementPublishResult(
            status="ok", tag_written=True, tag_name=tag_name
        )

    # ------------------------------------------------------------------
    # Write: item-level lineage, PO line -> GRN line
    # ------------------------------------------------------------------

    def write_match_lineage(
        self,
        *,
        po_item_guid: uuid.UUID | str,
        grn_item_guid: uuid.UUID | str,
    ) -> ProcurementPublishResult:
        """Write the §9 step 5 lineage edge with a real audit timestamp.

        Raw MCP emission rather than `client.lineage.add_lineage()`: that
        convenience method has no parameter for the audit timestamp and always
        writes `auditStamp.time=0`. §9's definition of done requires the edge to
        carry a non-zero stamp, so the convenience wrapper cannot satisfy it —
        exactly the finding Log-5 and Log-6 already recorded twice.
        """
        from datahub.emitter.mcp import MetadataChangeProposalWrapper
        from datahub.metadata.schema_classes import (
            AuditStampClass,
            DatasetLineageTypeClass,
            UpstreamClass,
            UpstreamLineageClass,
        )

        downstream_urn = str(grn_item_dataset_urn(grn_item_guid))
        upstream_urn = str(purchase_order_item_dataset_urn(po_item_guid))
        now_ms = int(time.time() * 1000)
        audit_stamp = AuditStampClass(time=now_ms, actor=str(ACTOR_PROCUREMENT))

        try:
            self.client._graph.emit_mcp(
                MetadataChangeProposalWrapper(
                    entityUrn=downstream_urn,
                    aspect=UpstreamLineageClass(
                        upstreams=[
                            UpstreamClass(
                                dataset=upstream_urn,
                                type=DatasetLineageTypeClass.TRANSFORMED,
                                auditStamp=audit_stamp,
                            )
                        ]
                    ),
                )
            )
        except Exception as exc:
            logger.warning(
                "Failed to write match lineage %s -> %s: %s",
                upstream_urn,
                downstream_urn,
                exc,
            )
            return ProcurementPublishResult(
                status="failed", error=f"{type(exc).__name__}: {exc}"
            )

        logger.info(
            "Wrote PO->GRN match lineage %s -> %s at %dms",
            upstream_urn,
            downstream_urn,
            now_ms,
        )
        return ProcurementPublishResult(status="ok", lineage_written=True)

    # ------------------------------------------------------------------
    # Orchestration: everything one processed GRN line needs
    # ------------------------------------------------------------------

    def publish_match_result(
        self,
        *,
        tenant_guid: uuid.UUID | str,
        sku: str,
        product_name: str,
        match_status: str,
        grn_item_guid: uuid.UUID | str,
        matched_po_item_guid: uuid.UUID | str | None,
    ) -> ProcurementPublishResult:
        """Tag + lineage for one line, in that order.

        A receiving exception gets a tag but no lineage edge — there is no PO line
        for it to be downstream of, which is the whole reason it is an exception.
        """
        tag_result = self.write_match_tag(
            tenant_guid=tenant_guid,
            sku=sku,
            product_name=product_name,
            match_status=match_status,
        )

        if matched_po_item_guid is None:
            return tag_result

        lineage_result = self.write_match_lineage(
            po_item_guid=matched_po_item_guid,
            grn_item_guid=grn_item_guid,
        )

        # Either write failing is worth surfacing, and they fail independently:
        # "tagged but not linked" is a different repair from "linked but untagged".
        if "failed" in (tag_result.status, lineage_result.status):
            return ProcurementPublishResult(
                status="failed",
                tag_written=tag_result.tag_written,
                tag_name=tag_result.tag_name,
                lineage_written=lineage_result.lineage_written,
                error=tag_result.error or lineage_result.error,
            )

        return ProcurementPublishResult(
            status="ok",
            tag_written=tag_result.tag_written,
            tag_name=tag_result.tag_name,
            lineage_written=lineage_result.lineage_written,
        )
