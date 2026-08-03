"""Shared DataHub identity and client construction for Ant WMS.

Everything in here is a deterministic URN or the one blessed way to build a
`DataHubClient`. Both the bootstrap script (`app.scripts.bootstrap_datahub`) and
the agents import from here, so an actor URN or an ownership type is written down
exactly once: if the bootstrap registers an actor under one id and an agent
claimed ownership under another, the audit trail silently stops joining up.

The import direction is deliberate — a script importing shared library code is
the natural way round; `app/agents/` importing from `app/scripts/` would not be.
"""

from __future__ import annotations

import uuid

from datahub.metadata.urns import (
    CorpUserUrn,
    DataFlowUrn,
    DataJobUrn,
    DatasetUrn,
    DomainUrn,
    OwnershipTypeUrn,
)
from datahub.sdk.main_client import DataHubClient

from app.config import settings

# ---------------------------------------------------------------------------
# Platforms and environments
# ---------------------------------------------------------------------------

# The Postgres tables in schema.sql are what the canonical datasets mirror. Bare
# table names (rather than db.schema.table) match how agent_specifications.md
# §1.1 names them, and keep the URNs short enough for agent tools to carry
# inline.
PLATFORM = "postgres"
ENV = "PROD"

# Raw uploads are staged files in Supabase Storage, not tables, so they get their
# own platform. Keeping them off `postgres` is what makes "find every prior raw
# upload" a one-filter search rather than a name-prefix guess.
RAW_UPLOAD_PLATFORM = "file"

# Per-SKU entities live on their own platform so they're distinguishable from both
# table-level datasets and raw uploads. These are the entities that demand-
# classification tags attach to (written by Market Trend Analyst, read by Putaway
# Planner and Warehouse Optimization). One entity per (tenant, sku) — lightweight,
# created on first write, queried by the Putaway Planner's tag-read and by the
# Market Trend Analyst's tag-write.
SKU_PLATFORM = "ant-wms-sku"

# Individual purchase-order and goods-receipt *lines*, as opposed to the
# table-level datasets those rows live in. On their own platform for the same
# reason SKU_PLATFORM is: a row-scoped entity is a different kind of thing from a
# table, and mixing per-row URNs into `postgres` would mean a search for
# app_nwms_grn_item returned the table plus every line ever received. Both ends
# of the §9 lineage edge live here, so the edge stays platform-consistent.
PROCUREMENT_LINE_PLATFORM = "ant-wms-procurement-line"

# The orchestrator every agent-authored *process* entity hangs off — data flows
# and data jobs, not datasets (agent_specifications.md §3). Keeping agent
# processes off `postgres`/`file` is what makes the lineage graph readable: a
# transform node is visibly a different kind of thing from the datasets it sits
# between.
AGENT_FLOW_PLATFORM = "ant-wms-agent"

# The one flow the inventory import's generated transforms belong to. Static —
# every import job is a *job* inside this flow, not a flow of its own.
IMPORT_FLOW_NAME = "ant-wms-data-import"

# The flow the Warehouse Optimization Agent's reslot decisions belong to
# (agent_specifications.md §7 step 1). Deliberately *not* IMPORT_FLOW_NAME even
# though both hang off AGENT_FLOW_PLATFORM: a scored one-time decision and a
# re-runnable transform script are different kinds of process node, and keeping
# them in separate flows is what makes DataHub's job browser show two named
# pipelines rather than one undifferentiated bucket of "process entities".
DECISION_FLOW_NAME = "ant-wms-warehouse-optimization"

# ---------------------------------------------------------------------------
# Domains (agent_specifications.md §1.3)
# ---------------------------------------------------------------------------

DOMAIN_INVENTORY = DomainUrn("ant-wms-inventory")
DOMAIN_DEMAND = DomainUrn("ant-wms-demand-forecasting")
DOMAIN_WAREHOUSE_OPS = DomainUrn("ant-wms-warehouse-ops")

# Trading partners and what gets ordered from them. Entity Management (PRD §3.12)
# is its first consumer; the Purchase Order feature (§3.13) reuses this same
# constant rather than declaring a domain of its own.
DOMAIN_PROCUREMENT = DomainUrn("ant-wms-procurement")

# ---------------------------------------------------------------------------
# Ownership model (agent_specifications.md §1.5)
# ---------------------------------------------------------------------------

# The custom ownership type that separates agent authorship from human
# authorship. Attaching it is what makes the audit trail answer "which agent
# wrote this?" rather than just "something wrote this".
OWNERSHIP_TYPE_AI_AGENT = OwnershipTypeUrn("ant-wms-ai-agent")

ACTOR_DATA_ENGINEER = CorpUserUrn("ant-wms-data-engineer-agent")
ACTOR_PUTAWAY_PLANNER = CorpUserUrn("ant-wms-putaway-planner-agent")
ACTOR_TREND_ANALYST = CorpUserUrn("ant-wms-market-trend-analyst")
ACTOR_OPTIMIZATION = CorpUserUrn("ant-wms-warehouse-optimization-agent")
ACTOR_WAREHOUSE_MANAGER = CorpUserUrn("ant-wms-warehouse-manager")

# Deterministic PO-vs-GRN reconciliation (agent_specifications.md §9). An actor,
# but pointedly not an *agent* actor: it carries a standard ownership type, never
# OWNERSHIP_TYPE_AI_AGENT, because no LLM is involved in what it asserts.
ACTOR_PROCUREMENT = CorpUserUrn("ant-wms-procurement-matching")


# ---------------------------------------------------------------------------
# Deterministic URNs
# ---------------------------------------------------------------------------


def dataset_urn(table: str) -> DatasetUrn:
    """The deterministic dataset URN for a Postgres table in schema.sql."""
    return DatasetUrn(platform=PLATFORM, name=table, env=ENV)


def raw_upload_dataset_name(tenant_guid: uuid.UUID | str, job_guid: uuid.UUID | str) -> str:
    """`raw_upload.<tenant>.<job_guid>`, per agent_specifications.md §2 step 2."""
    return f"raw_upload.{tenant_guid}.{job_guid}"


def raw_upload_dataset_urn(
    tenant_guid: uuid.UUID | str, job_guid: uuid.UUID | str
) -> DatasetUrn:
    """The deterministic dataset URN for one import job's staged file.

    Derived purely from (tenant, job) so the same job always resolves to the same
    entity — which is what lets a later import find its predecessors by search and
    reuse their confirmed mapping instead of guessing cold.
    """
    return DatasetUrn(
        platform=RAW_UPLOAD_PLATFORM,
        name=raw_upload_dataset_name(tenant_guid, job_guid),
        env=ENV,
    )


def raw_upload_search_prefix(tenant_guid: uuid.UUID | str) -> str:
    """The name prefix every one of a tenant's raw uploads shares."""
    return f"raw_upload.{tenant_guid}."


def import_flow_urn() -> DataFlowUrn:
    """The single flow every generated import transform is a job inside."""
    return DataFlowUrn(
        orchestrator=AGENT_FLOW_PLATFORM, flow_id=IMPORT_FLOW_NAME, cluster=ENV
    )


def import_transform_job_name(
    tenant_guid: uuid.UUID | str, job_guid: uuid.UUID | str
) -> str:
    """`transform-<tenant>-<job_guid>`, per agent_specifications.md §3 step 3."""
    return f"transform-{tenant_guid}-{job_guid}"


def import_transform_job_urn(
    tenant_guid: uuid.UUID | str, job_guid: uuid.UUID | str
) -> DataJobUrn:
    """The deterministic process-entity URN for one import job's transform.

    Derived from (tenant, job) like every other URN here, so re-committing a job
    updates the same process node rather than adding a second one — and so code
    that only writes *around* the process entity (the findings document, say) can
    name it without having built it.
    """
    return DataJobUrn(
        flow=import_flow_urn(), job_id=import_transform_job_name(tenant_guid, job_guid)
    )


def decision_flow_urn() -> DataFlowUrn:
    """The single flow every reslot decision is a job inside."""
    return DataFlowUrn(
        orchestrator=AGENT_FLOW_PLATFORM, flow_id=DECISION_FLOW_NAME, cluster=ENV
    )


def decision_process_job_name(
    tenant_guid: uuid.UUID | str, shuffle_task_guid: uuid.UUID | str
) -> str:
    """`reslot-decision-<tenant>-<shuffle_task_guid>`, per agent_specifications.md §7 step 1."""
    return f"reslot-decision-{tenant_guid}-{shuffle_task_guid}"


def decision_process_job_urn(
    tenant_guid: uuid.UUID | str, shuffle_task_guid: uuid.UUID | str
) -> DataJobUrn:
    """The deterministic process-entity URN for one shuffle task's decision.

    Derived from (tenant, task) so nothing has to persist it — `ShuffleTask` has
    no `process_urn` column and needs none, exactly like the rationale document's
    URN, which is likewise re-derived on demand from the task GUID.
    """
    return DataJobUrn(
        flow=decision_flow_urn(),
        job_id=decision_process_job_name(tenant_guid, shuffle_task_guid),
    )


def sku_dataset_urn(tenant_guid: uuid.UUID | str, sku: str) -> DatasetUrn:
    """The deterministic dataset URN for one SKU's per-product entity.

    This is the entity that demand-classification tags attach to and that the
    Putaway Planner reads from. One per (tenant, sku) — the Market Trend Analyst
    writes them, the Putaway Planner and Warehouse Optimization Agent read them.
    Created on first write (upsert semantics), so a read on a URN that doesn't
    exist yet means "no demand tag" rather than an error.
    """
    return DatasetUrn(platform=SKU_PLATFORM, name=f"{tenant_guid}.{sku}", env=ENV)


def purchase_order_item_dataset_urn(item_guid: uuid.UUID | str) -> DatasetUrn:
    """The deterministic entity URN for one purchase-order line.

    The upstream end of the §9 lineage edge. Keyed by the row's own GUID rather
    than (tenant, po, product): the GUID is already globally unique, and deriving
    the URN from it means nothing has to be persisted to find the entity again.
    """
    return DatasetUrn(
        platform=PROCUREMENT_LINE_PLATFORM,
        name=f"app_nwms_purchase_order_item.{item_guid}",
        env=ENV,
    )


def grn_item_dataset_urn(item_guid: uuid.UUID | str) -> DatasetUrn:
    """The deterministic entity URN for one goods-receipt line.

    The downstream end of the §9 lineage edge. Same platform and same
    `<table>.<guid>` shape as the PO-line URN above, so the edge reads as one
    coherent hop rather than two unrelated naming schemes bolted together.
    """
    return DatasetUrn(
        platform=PROCUREMENT_LINE_PLATFORM,
        name=f"app_nwms_grn_item.{item_guid}",
        env=ENV,
    )


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


def build_client() -> DataHubClient:
    """Build the client from app config, not from the ambient environment.

    DataHubClient.from_env() would read DATAHUB_GMS_URL / ~/.datahubenv, which is
    a different source of truth from the backend's .env and would silently point
    at the wrong instance.
    """
    return DataHubClient(
        server=settings.datahub_gms_url,
        token=settings.datahub_pat or None,
    )
