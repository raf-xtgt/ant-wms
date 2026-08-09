"""Orchestration entry point for the Market Trend Analyst Agent.

`run_cycle()` is the one async function the router (and tests) import. It
coordinates the deterministic steps, the two LLM calls, and the persist step
in the order specified by agent_specifications.md §5:

  Step 1 — Dataset discovery (deterministic)
  Step 2 — Trust gate (deterministic)
  Step 3 — Velocity query (deterministic SQL)
  LLM #1 — Category market-signal blurbs (google_search agent)
  LLM #2 — Classification (no-tools agent with output_schema)
  Step 4 — Persist (DataHub tags + documents, then Postgres)
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.datahub_trend_publisher import (
    DataHubTrendPublisher,
    ORDER_DATASET_URN,
    ORDER_ITEM_DATASET_URN,
)
from app.services.market_trend_analyst_service import (
    ClassifiedSku,
    CycleResult,
    MarketTrendAnalystService,
    MAX_PRODUCTS_PER_CYCLE,
    SkuVelocity,
)

logger = logging.getLogger(__name__)

# Valid classification values (for filtering LLM output)
VALID_CLASSIFICATIONS = frozenset({"trending-up", "declining-demand", "stable-demand"})


async def run_cycle(
    db: AsyncSession,
    tenant_guid: uuid.UUID,
    limit: int | None = None,
    datahub_publisher: DataHubTrendPublisher | None = None,
) -> CycleResult:
    """Run one full Market Trend Analyst cycle.

    Parameters
    ----------
    db : AsyncSession
        The database session for the velocity query and Postgres persist.
    tenant_guid : UUID
        The tenant to analyze.
    limit : int, optional
        Override MAX_PRODUCTS_PER_CYCLE for testing.
    datahub_publisher : DataHubTrendPublisher, optional
        Injected for testing; defaults to a real one.

    Returns
    -------
    CycleResult
        Full cycle outcome — status, counts, changes list.
    """
    publisher = datahub_publisher or DataHubTrendPublisher()
    effective_limit = limit or MAX_PRODUCTS_PER_CYCLE
    service = MarketTrendAnalystService(db)

    # ------------------------------------------------------------------
    # Step 1: Dataset discovery
    # ------------------------------------------------------------------
    logger.info("Market Trend Analyst: Step 1 — dataset discovery")
    discovered = publisher.discover_datasets()
    dataset_urns = [d["urn"] for d in discovered]
    logger.info(
        "  Discovered %d datasets: %s",
        len(discovered),
        [d["name"] for d in discovered],
    )

    # ------------------------------------------------------------------
    # Step 2: Trust gate
    # ------------------------------------------------------------------
    logger.info("Market Trend Analyst: Step 2 — trust gate")
    # The freshness assertion is evaluated lazily inside check_trust_gate(), which
    # is sync — so the one thing it cannot do for itself is the Postgres read.
    latest_order = await service.latest_order_date(tenant_guid)
    gate = publisher.check_trust_gate(
        dataset_urns,
        tenant_guid=tenant_guid,
        latest_order_date=latest_order,
    )
    logger.info("  Trust gate result: trusted=%s, failing=%d", gate.trusted, len(gate.failing_assertions))

    if not gate.trusted:
        # UNTRUSTED path: decline, publish document, stop.
        logger.info("  Source UNTRUSTED — declining this cycle.")

        # Count how many SKUs *would* have been eligible (cheap query for the
        # decline document's "impact" section).
        velocities = await service.query_velocity(tenant_guid, limit=effective_limit)
        skus_considered = len(velocities)

        decline_result = publisher.publish_decline(
            tenant_guid=tenant_guid,
            failing_assertions=gate.failing_assertions,
            skus_considered=skus_considered,
            dataset_urns=dataset_urns,
        )

        return CycleResult(
            status="declined",
            eligible_count=skus_considered,
            classified_count=0,
            skipped_count=0,
            trust_gate={
                "trusted": False,
                "failing_assertions": gate.failing_assertions,
                "datasets_checked": gate.datasets_checked,
            },
            datahub_decline={
                "status": decline_result.status,
                "document_urn": decline_result.document_urn,
                "error": decline_result.error,
            },
        )

    # ------------------------------------------------------------------
    # Step 3: Velocity query
    # ------------------------------------------------------------------
    logger.info("Market Trend Analyst: Step 3 — velocity query (limit=%d)", effective_limit)
    velocities = await service.query_velocity(tenant_guid, limit=effective_limit)
    logger.info("  Found %d eligible products", len(velocities))

    if not velocities:
        return CycleResult(
            status="classified",
            eligible_count=0,
            classified_count=0,
            skipped_count=0,
            trust_gate={
                "trusted": True,
                "failing_assertions": [],
                "datasets_checked": gate.datasets_checked,
            },
        )

    # Collect distinct categories
    categories = sorted({v.category for v in velocities if v.category})
    logger.info("  Distinct categories: %s", categories)

    # ------------------------------------------------------------------
    # LLM call #1: Category market-signal blurbs
    # ------------------------------------------------------------------
    logger.info("Market Trend Analyst: LLM #1 — category blurbs (%d categories)", len(categories))
    from app.agents.market_trend_analyst import search_agent as _search_mod
    fetch_category_blurbs = _search_mod.fetch_category_blurbs

    category_blurbs: dict[str, str] = {}
    if categories:
        try:
            category_blurbs = await fetch_category_blurbs(categories)
            logger.info("  Got blurbs for %d/%d categories", len(category_blurbs), len(categories))
        except Exception as exc:
            logger.warning("  Search agent failed entirely: %s — continuing without blurbs", exc)

    # ------------------------------------------------------------------
    # LLM call #2: Classification
    # ------------------------------------------------------------------
    logger.info("Market Trend Analyst: LLM #2 — classification (%d SKUs)", len(velocities))
    from app.agents.market_trend_analyst import classify_agent as _classify_mod
    classify_skus = _classify_mod.classify_skus

    velocity_dicts = [
        {
            "sku": v.sku,
            "product_name": v.product_name,
            "category": v.category,
            "current_velocity": v.current_velocity,
            "prior_velocity": v.prior_velocity,
        }
        for v in velocities
    ]

    raw_classifications = await classify_skus(velocity_dicts, category_blurbs)
    logger.info("  LLM returned %d classifications", len(raw_classifications))

    # Validate: only keep classifications for SKUs we actually sent, with valid values
    eligible_skus = {v.sku for v in velocities}
    validated: list[ClassifiedSku] = []
    for c in raw_classifications:
        if c.sku not in eligible_skus:
            logger.warning("  Ignoring hallucinated SKU: %s", c.sku)
            continue
        if c.classification not in VALID_CLASSIFICATIONS:
            logger.warning(
                "  Ignoring invalid classification '%s' for SKU %s",
                c.classification,
                c.sku,
            )
            continue
        validated.append(
            ClassifiedSku(
                sku=c.sku,
                classification=c.classification,
                rationale=c.rationale,
            )
        )

    logger.info("  Validated %d classifications", len(validated))

    # ------------------------------------------------------------------
    # Step 4: Persist — DataHub tags + documents, then Postgres
    # ------------------------------------------------------------------
    logger.info("Market Trend Analyst: Step 4 — persist (%d SKUs)", len(validated))

    # Build lookups
    velocity_map = {v.sku: v for v in velocities}
    changes: list[dict] = []
    errors: list[str] = []

    for classified in validated:
        v = velocity_map[classified.sku]

        # Get previous classification for the change record
        previous_classification = None
        # We'll read the current Postgres value (already loaded in the velocity query's Product)
        # but it's simpler to just note we're overwriting — the router response shows both.
        # Actually, let's read it from the product model:
        from sqlalchemy import select as sa_select
        from app.models.app_nwms_product_model import Product

        prod_result = await db.execute(
            sa_select(Product.demand_classification).where(
                Product.guid == v.product_guid,
                Product.tenant_guid == tenant_guid,
            )
        )
        prev_row = prod_result.scalar_one_or_none()
        previous_classification = prev_row if prev_row else "stable-demand"

        # 4a: Write demand tag to DataHub
        tag_result = publisher.write_demand_tag(
            tenant_guid=tenant_guid,
            sku=classified.sku,
            product_name=v.product_name,
            new_tag=classified.classification,
        )
        if tag_result.status == "failed":
            errors.append(f"Tag write failed for {classified.sku}: {tag_result.error}")

        # 4b: Write rationale document to DataHub
        doc_result = publisher.publish_rationale(
            tenant_guid=tenant_guid,
            sku=classified.sku,
            product_name=v.product_name,
            classification=classified.classification,
            rationale=classified.rationale,
            current_velocity=v.current_velocity,
            prior_velocity=v.prior_velocity,
            category=v.category,
            category_blurb=category_blurbs.get(v.category) if v.category else None,
        )
        if doc_result.status == "failed":
            errors.append(f"Doc write failed for {classified.sku}: {doc_result.error}")

        # Step 9: lineage edge from the source data to this classification —
        # what the Warehouse Optimization Agent's staleness check walks.
        lineage_result = publisher.write_lineage_edge(tenant_guid, classified.sku)
        if lineage_result.status == "failed":
            errors.append(f"Lineage write failed for {classified.sku}: {lineage_result.error}")

        changes.append({
            "sku": classified.sku,
            "previous_classification": previous_classification,
            "new_classification": classified.classification,
            "rationale": classified.rationale,
            "datahub_tag": tag_result.status,
            "datahub_doc": doc_result.status,
        })

    # 4c: Persist to Postgres (one commit for all)
    updated_count = await service.persist_classifications(
        tenant_guid=tenant_guid,
        velocities=velocities,
        classifications=validated,
    )
    logger.info("  Updated %d products in Postgres", updated_count)

    skipped = len(velocities) - len(validated)

    return CycleResult(
        status="classified",
        eligible_count=len(velocities),
        classified_count=len(validated),
        skipped_count=skipped,
        trust_gate={
            "trusted": True,
            "failing_assertions": [],
            "datasets_checked": gate.datasets_checked,
        },
        changes=changes,
        errors=errors if errors else [],
    )
