"""Idempotent DataHub bootstrap for Ant WMS.

Populates the local DataHub instance with the metadata structure the four AI
agents read from and write to. Every entity uses a hand-chosen, deterministic
URN, so re-running this script updates in place and never creates duplicates.

Run it from the backend directory with the venv active::

    python -m app.scripts.bootstrap_datahub

Phases (each independently idempotent, in dependency order):

    1A  domains                 4 domains
    1B  glossary                1 node + 9 terms
    1C  ownership model         1 custom ownership type + 6 actors
    1D  datasets                12 dataset entities with described, term-linked fields
    1E  tags                    7 tags with heatmap-matched colors
    2F  agent registry          4 agents in DataHub's native AI Agent Registry
    2G  data product            1 data product bundling all 12 datasets
    2H  freshness assertion     1 assertion on app_nwms_order, left failing
    2I  documents               2 Institutional Knowledge documents

Source of truth for what gets created: ``documentation/agent_specifications.md``
section 1 (bootstrap) and sections 2/4/5/6 (the four agents).

Known environment constraint (phase 2F)
---------------------------------------
The AI Agent Registry needs two things:

1. ``datahub.api.entities.agent`` — added in acryl-datahub 1.6.0.16. Resolved:
   requirements.txt now force-pins ``acryl-datahub[datahub-rest]>=1.6.0.16``
   directly (``datahub-agent-context[google-adk]``'s own metadata pins
   acryl-datahub==1.6.0.6 exactly, a stale/mismatched pin on Acryl's side —
   see the comment in requirements.txt).
2. An ``aiAgent`` entity type in the DataHub server's EntityRegistry. Not yet
   resolved: verified absent on both quickstart v1.5.0.6 and the v1.6.0 stable
   channel (2026-07-30). This entity type isn't in any tagged OSS release
   yet — it may only exist on the unreleased master branch
   (``datahub docker quickstart --version quickstart``, untested/unstable).

Phase 2F probes for both and skips with an explanation rather than failing the
run. Once DataHub ships a tagged release with the aiAgent entity type,
re-running this script registers the four agents with no code change.
"""

from __future__ import annotations

import time
import warnings
from dataclasses import dataclass, field
from typing import Optional, Sequence

# Imported from submodules rather than `datahub.sdk` directly: the package's
# __getattr__ emits an ExperimentalWarning for every top-level import.
from datahub.emitter.mcp import MetadataChangeProposalWrapper
from datahub.errors import IngestionAttributionWarning
from datahub.metadata import schema_classes as models
from datahub.metadata.urns import (
    AssertionUrn,
    CorpUserUrn,
    DomainUrn,
    GlossaryNodeUrn,
    GlossaryTermUrn,
    TagUrn,
)
from datahub.sdk.dataset import Dataset
from datahub.sdk.document import Document
from datahub.sdk.glossary_node import GlossaryNode
from datahub.sdk.glossary_term import GlossaryTerm
from datahub.sdk.main_client import DataHubClient
from datahub.sdk.tag import Tag

# Every URN this script and the agents both need lives in app.agents.datahub_client
# so it is written down exactly once. If the actor an agent claims ownership under
# ever drifted from the actor registered here, the audit trail would silently stop
# joining up.
from app.agents.datahub_client import (
    ACTOR_DATA_ENGINEER,
    ACTOR_OPTIMIZATION,
    ACTOR_PROCUREMENT,
    ACTOR_PUTAWAY_PLANNER,
    ACTOR_TREND_ANALYST,
    ACTOR_WAREHOUSE_MANAGER,
    DOMAIN_DEMAND,
    DOMAIN_INVENTORY,
    DOMAIN_PROCUREMENT,
    DOMAIN_WAREHOUSE_OPS,
    ENV,
    OWNERSHIP_TYPE_AI_AGENT,
    PLATFORM,
    build_client,
    dataset_urn,
)
from app.config import settings

# Re-declaring an entity's full desired state on every run is the whole point of
# this script; the SDK's "you are partially overwriting" warning is noise here.
warnings.filterwarnings("ignore", category=IngestionAttributionWarning)


# ---------------------------------------------------------------------------
# Deterministic identity
# ---------------------------------------------------------------------------

# PLATFORM, ENV, dataset_urn(), the domains, the ownership type and the five
# actors are imported from app.agents.datahub_client above — they are shared with
# the agents. What stays here is bootstrap-only: this script is the sole writer
# of the glossary, tags, data product and assertion.
#
# Every id below is hand-chosen and prefixed so a shared DataHub instance can
# host Ant WMS alongside anything else without collisions.
GLOSSARY_NODE = GlossaryNodeUrn("ant-wms")

TERM_SKU = GlossaryTermUrn("ant-wms-sku")
TERM_REORDER_POINT = GlossaryTermUrn("ant-wms-reorder-point")
TERM_BIN_LOCATION = GlossaryTermUrn("ant-wms-bin-location")
TERM_UNIT_COST = GlossaryTermUrn("ant-wms-unit-cost")
TERM_DEMAND_CLASSIFICATION = GlossaryTermUrn("ant-wms-demand-classification")
TERM_PICK_PATH_COST = GlossaryTermUrn("ant-wms-pick-path-cost")
TERM_INVENTORY_AGING = GlossaryTermUrn("ant-wms-inventory-aging")
TERM_PURCHASE_ORDER = GlossaryTermUrn("ant-wms-purchase-order")
TERM_RECEIVING_VARIANCE = GlossaryTermUrn("ant-wms-receiving-variance")

DATA_PRODUCT_URN = "urn:li:dataProduct:ant-wms"
ORDER_FRESHNESS_ASSERTION_ID = "ant-wms-order-freshness"


# ---------------------------------------------------------------------------
# Readable, demo-narratable output
# ---------------------------------------------------------------------------


class Reporter:
    """Prints per-entity create/update lines and tallies them per phase.

    The output is read aloud in the demo video and pasted into
    documentation/datahub/DATAHUB_BUILD_LOG.md, so it favours legibility over
    log-parseability.
    """

    def __init__(self) -> None:
        self.created = 0
        self.updated = 0
        self.skipped = 0

    def phase(self, label: str, detail: str) -> None:
        print()
        print(f"=== {label} — {detail}")

    def created_entity(self, kind: str, name: str, note: str = "") -> None:
        self.created += 1
        self._line("CREATED", kind, name, note)

    def updated_entity(self, kind: str, name: str, note: str = "") -> None:
        self.updated += 1
        self._line("EXISTS ", kind, name, note or "updated in place")

    def skipped_entity(self, kind: str, name: str, note: str) -> None:
        self.skipped += 1
        self._line("SKIPPED", kind, name, note)

    def upserted(self, existed: bool, kind: str, name: str, note: str = "") -> None:
        if existed:
            self.updated_entity(kind, name, note)
        else:
            self.created_entity(kind, name, note)

    def note(self, text: str) -> None:
        print(f"    {text}")

    @staticmethod
    def _line(verb: str, kind: str, name: str, note: str) -> None:
        suffix = f"  ({note})" if note else ""
        print(f"  [{verb}] {kind:<16} {name}{suffix}")


# ---------------------------------------------------------------------------
# Phase 1A — domains
# ---------------------------------------------------------------------------

# There is no datahub.sdk.Domain class; domains are created by emitting the raw
# domainProperties aspect. DataHubGraph.get_domain_properties() reads the same
# aspect back, which is how the existence check below stays symmetric.
DOMAINS: list[tuple[DomainUrn, str, str]] = [
    (
        DOMAIN_INVENTORY,
        "Inventory",
        "Canonical product and stock data: what exists, how much of it, and what it cost.",
    ),
    (
        DOMAIN_DEMAND,
        "Demand Forecasting",
        "Sales signal and the Market Trend Analyst's demand-trajectory verdicts derived from it.",
    ),
    (
        DOMAIN_WAREHOUSE_OPS,
        "Warehouse Ops",
        "Physical floor geometry, placement work, and relocation work — where stock sits and why it should move.",
    ),
    (
        DOMAIN_PROCUREMENT,
        "Procurement",
        "Trading partners and what is ordered from them: who goods are bought from and who they ship out to.",
    ),
]


def create_domains(client: DataHubClient, report: Reporter) -> None:
    report.phase("PHASE 1A", "domains (agent_specifications.md §1.3)")
    graph = client._graph

    for urn, name, description in DOMAINS:
        existed = graph.exists(str(urn))
        graph.emit_mcp(
            MetadataChangeProposalWrapper(
                entityUrn=str(urn),
                aspect=models.DomainPropertiesClass(name=name, description=description),
            )
        )
        report.upserted(existed, "domain", name)


# ---------------------------------------------------------------------------
# Phase 1B — glossary
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TermSpec:
    urn: GlossaryTermUrn
    display_name: str
    definition: str
    # Set for the two §1.2 terms that are derived at query time rather than read
    # from a column. Recorded on the term so an agent can tell the difference.
    computation: Optional[str] = None


TERMS: list[TermSpec] = [
    TermSpec(
        TERM_SKU,
        "SKU",
        "The stock-keeping unit code that identifies one distinct product, unique per "
        "tenant rather than globally — the same SKU string may legitimately belong to "
        "two different tenants.",
    ),
    TermSpec(
        TERM_REORDER_POINT,
        "Reorder Point",
        "The on-hand quantity at or below which a SKU should be replenished before it "
        "risks stocking out.",
    ),
    TermSpec(
        TERM_BIN_LOCATION,
        "Bin Location",
        "The smallest addressable storage position on the warehouse floor, identified by "
        "its Row-Aisle-Shelf-Bin code (for example A-01-02-03).",
    ),
    TermSpec(
        TERM_UNIT_COST,
        "Unit Cost",
        "The acquisition cost of a single unit of a SKU, used to value the stock on hand.",
    ),
    TermSpec(
        TERM_DEMAND_CLASSIFICATION,
        "Demand Classification",
        "The Market Trend Analyst's verdict on a SKU's demand trajectory: exactly one of "
        "trending-up, declining-demand, or stable-demand.",
    ),
    TermSpec(
        TERM_PICK_PATH_COST,
        "Pick Path Cost",
        "A derived measure of how far a storage location is from dispatch, where a lower "
        "value means faster to pick from; no column stores it.",
        computation=(
            "Distance from the location's parent app_nwms_wh_layout_node (x, y) to the "
            "nearest node with type IN ('shipping', 'packing-station') on the same "
            "warehouse floor."
        ),
    ),
    TermSpec(
        TERM_INVENTORY_AGING,
        "Inventory Aging",
        "A derived measure of how long a specific inventory row has sat untouched; no "
        "column stores it.",
        computation=(
            "now() - app_nwms_inventory.last_movement_date, falling back to "
            "app_nwms_inventory.created_date when the row has never moved."
        ),
    ),
    TermSpec(
        TERM_PURCHASE_ORDER,
        "Purchase Order",
        "A commitment to a supplier to buy specific quantities of specific SKUs — an "
        "expectation that goods will arrive, not a record that they did. Finalizing one "
        "locks its lines but creates no stock; stock appears only when a linked goods "
        "receipt is finalized and matched against those lines.",
    ),
    TermSpec(
        TERM_RECEIVING_VARIANCE,
        "Receiving Variance",
        "Any disagreement between what a purchase order expected and what a linked goods "
        "receipt actually delivered: either a quantity differing from the outstanding "
        "amount on the PO line, or a SKU that was never on the PO at all. Recorded on "
        "the receipt line as match_status, and surfaced as a tag on the affected SKU.",
    ),
]


def create_glossary(client: DataHubClient, report: Reporter) -> None:
    report.phase("PHASE 1B", "glossary terms (agent_specifications.md §1.2)")
    graph = client._graph

    node_existed = graph.exists(str(GLOSSARY_NODE))
    client.entities.upsert(
        GlossaryNode(
            id=GLOSSARY_NODE.name,
            display_name="Ant WMS",
            definition=(
                "Shared vocabulary for the Ant WMS agent chain. Every term here is the "
                "grounding reference the Data Engineer Agent maps ambiguous incoming "
                "column names against, so it lands on the right concept rather than a "
                "same-ish-sounding one."
            ),
        )
    )
    report.upserted(node_existed, "glossary node", "Ant WMS")

    for spec in TERMS:
        existed = graph.exists(str(spec.urn))
        client.entities.upsert(
            GlossaryTerm(
                id=spec.urn.name,
                display_name=spec.display_name,
                definition=spec.definition,
                parent_node=GLOSSARY_NODE,
                custom_properties=(
                    {"value_type": "derived", "computation": spec.computation}
                    if spec.computation
                    else {"value_type": "stored_column"}
                ),
            )
        )
        note = "derived, not a stored column" if spec.computation else ""
        report.upserted(existed, "glossary term", spec.display_name, note)


# ---------------------------------------------------------------------------
# Phase 1C — ownership model
# ---------------------------------------------------------------------------

AGENT_ACTORS: list[tuple[CorpUserUrn, str, str]] = [
    (
        ACTOR_DATA_ENGINEER,
        "Data Engineer Agent",
        "Maps messy client spreadsheets onto the canonical schema and writes lineage + "
        "quality findings back to DataHub.",
    ),
    (
        ACTOR_PUTAWAY_PLANNER,
        "Putaway Planner Agent",
        "Suggests a first storage location for newly-received stock, with a confidence "
        "score and rationale.",
    ),
    (
        ACTOR_TREND_ANALYST,
        "Market Trend Analyst",
        "Classifies each SKU's demand trajectory and writes the verdict as a tag.",
    ),
    (
        ACTOR_OPTIMIZATION,
        "Warehouse Optimization Agent",
        "Turns demand classifications into concrete relocation tasks for stock already "
        "placed.",
    ),
]


def create_ownership_model(client: DataHubClient, report: Reporter) -> None:
    report.phase("PHASE 1C", "custom ownership type 'AI Agent' + actors (§1.5)")
    graph = client._graph

    now = int(time.time() * 1000)
    stamp = models.AuditStampClass(time=now, actor="urn:li:corpuser:datahub")

    existed = graph.exists(str(OWNERSHIP_TYPE_AI_AGENT))
    graph.emit_mcp(
        MetadataChangeProposalWrapper(
            entityUrn=str(OWNERSHIP_TYPE_AI_AGENT),
            aspect=models.OwnershipTypeInfoClass(
                name="AI Agent",
                description=(
                    "An autonomous agent that produced this metadata. Distinct from the "
                    "standard ownership types on purpose: it separates what an agent "
                    "asserted from what a human asserted, which is what makes the audit "
                    "trail worth having."
                ),
                created=stamp,
                lastModified=stamp,
            ),
        )
    )
    report.upserted(existed, "ownership type", "AI Agent")

    # The four agents need to exist as actors before anything can name them as an
    # owner. The human business owner from §1.5's example lives here too.
    for urn, display_name, title in AGENT_ACTORS:
        actor_existed = graph.exists(str(urn))
        graph.emit_mcp(
            MetadataChangeProposalWrapper(
                entityUrn=str(urn),
                aspect=models.CorpUserInfoClass(
                    active=True,
                    displayName=display_name,
                    title=title,
                    system=True,
                ),
            )
        )
        report.upserted(actor_existed, "actor (agent)", display_name)

    # Registered outside AGENT_ACTORS on purpose. That list means "LLM agent" —
    # it is iterated above to attach OWNERSHIP_TYPE_AI_AGENT, and phase 2F walks
    # the same four into the AI Agent Registry. PO-vs-GRN matching is exact
    # arithmetic with no model in the loop (agent_specifications.md §9), so it
    # gets its own identity and a standard ownership type wherever it claims
    # something. Lumping it in would erase the distinction §1.5 exists to draw.
    procurement_existed = graph.exists(str(ACTOR_PROCUREMENT))
    graph.emit_mcp(
        MetadataChangeProposalWrapper(
            entityUrn=str(ACTOR_PROCUREMENT),
            aspect=models.CorpUserInfoClass(
                active=True,
                displayName="Procurement Matching",
                title="Deterministic PO-vs-GRN reconciliation — not an LLM agent.",
                system=True,
            ),
        )
    )
    report.upserted(
        procurement_existed,
        "actor (system)",
        "Procurement Matching",
        "deterministic, not an LLM agent",
    )

    human_existed = graph.exists(str(ACTOR_WAREHOUSE_MANAGER))
    graph.emit_mcp(
        MetadataChangeProposalWrapper(
            entityUrn=str(ACTOR_WAREHOUSE_MANAGER),
            aspect=models.CorpUserInfoClass(
                active=True,
                displayName="Warehouse Manager",
                title="Business owner of the product catalogue and floor layout.",
            ),
        )
    )
    report.upserted(human_existed, "actor (human)", "Warehouse Manager")


# ---------------------------------------------------------------------------
# Phase 1D — dataset entities
# ---------------------------------------------------------------------------

# One (field_name, native_type, description, glossary_term) per key field named in
# §1.1. Only the fields that section calls out are declared — the tables have more
# columns, but the point of these entities is the agent-facing contract, not a
# schema dump.
Field = tuple[str, str, str, Optional[GlossaryTermUrn]]


@dataclass(frozen=True)
class DatasetSpec:
    table: str
    description: str
    domain: DomainUrn
    fields: Sequence[Field]
    # (actor, ownership type) pairs. Agent actors always carry the custom
    # AI Agent type; humans carry a standard one.
    owners: Sequence[tuple[CorpUserUrn, object]] = field(default_factory=tuple)


AI_AGENT = OWNERSHIP_TYPE_AI_AGENT
BUSINESS_OWNER = models.OwnershipTypeClass.BUSINESS_OWNER

DATASETS: list[DatasetSpec] = [
    DatasetSpec(
        table="app_nwms_product",
        description=(
            "SKU master. Also the entity the Market Trend Analyst tags with a demand "
            "classification and the Putaway Planner attaches its placement rationale to, "
            "which makes this the busiest handoff point in the agent chain."
        ),
        domain=DOMAIN_INVENTORY,
        fields=[
            ("sku", "VARCHAR(255)", "Tenant-unique product code.", TERM_SKU),
            ("name", "VARCHAR(255)", "Human-readable product name.", None),
            (
                "description",
                "TEXT",
                "Free-text product description. A common column in supplier "
                "spreadsheets, so it is a live target for the Data Engineer "
                "Agent's column mapping.",
                None,
            ),
            (
                "category",
                "VARCHAR(255)",
                "Free-text grouping used as the external trend-signal lookup key.",
                None,
            ),
            (
                "unit_cost",
                "NUMERIC(12,2)",
                "Acquisition cost of one unit.",
                TERM_UNIT_COST,
            ),
            (
                "reorder_point",
                "BIGINT",
                "On-hand quantity at or below which this SKU should be replenished.",
                TERM_REORDER_POINT,
            ),
            (
                "demand_classification",
                "VARCHAR(50)",
                "Latest verdict written by the Market Trend Analyst: trending-up, "
                "declining-demand, or stable-demand. The DataHub tag is the "
                "authoritative copy; this column mirrors it for the UI.",
                TERM_DEMAND_CLASSIFICATION,
            ),
            (
                "demand_rationale",
                "TEXT",
                "Short prose explanation for the current demand_classification.",
                None,
            ),
            (
                "last_analysis_date",
                "TIMESTAMP",
                "When the Market Trend Analyst last classified this SKU.",
                None,
            ),
        ],
        owners=[
            (ACTOR_DATA_ENGINEER, AI_AGENT),
            (ACTOR_TREND_ANALYST, AI_AGENT),
            (ACTOR_WAREHOUSE_MANAGER, BUSINESS_OWNER),
        ],
    ),
    DatasetSpec(
        table="app_nwms_inventory",
        description=(
            "On-hand stock by location and optional batch. A row with a null "
            "layout_node_location_guid is unlocated stock awaiting putaway — that null is "
            "the trigger condition for the Putaway Planner Agent."
        ),
        domain=DOMAIN_INVENTORY,
        fields=[
            ("product_guid", "UUID", "The SKU this stock belongs to.", TERM_SKU),
            (
                "batch_guid",
                "UUID",
                "Optional batch, for expiry-tracked stock.",
                None,
            ),
            (
                "layout_node_location_guid",
                "UUID",
                "Where this stock physically sits. Null means unlocated — received but "
                "not yet put away.",
                TERM_BIN_LOCATION,
            ),
            (
                "quantity_on_hand",
                "BIGINT",
                "Units currently held at this location. Constrained non-negative.",
                None,
            ),
            (
                "last_movement_date",
                "TIMESTAMP",
                "When this row last changed, and the basis for its inventory aging.",
                TERM_INVENTORY_AGING,
            ),
        ],
        owners=[
            (ACTOR_DATA_ENGINEER, AI_AGENT),
            (ACTOR_WAREHOUSE_MANAGER, BUSINESS_OWNER),
        ],
    ),
    DatasetSpec(
        table="app_nwms_wh_layout_node",
        description=(
            "Zones, racks and shelves as parent geometry on the warehouse floor. The x/y "
            "grid coordinates here are what make pick path cost computable without "
            "inventing a new column."
        ),
        domain=DOMAIN_WAREHOUSE_OPS,
        fields=[
            ("warehouse_guid", "UUID", "Owning warehouse.", None),
            ("floor_guid", "UUID", "Owning floor within the warehouse.", None),
            (
                "category",
                "VARCHAR(50)",
                "Either 'storage' (holds stock) or 'zone' (functional area).",
                None,
            ),
            (
                "type",
                "VARCHAR(50)",
                "rack, shelf, pallet, receiving, shipping, packing-station. The "
                "shipping/packing-station values are the reference points pick path cost "
                "measures distance to.",
                None,
            ),
            (
                "x",
                "BIGINT",
                "Grid column of this node's top-left corner. An input to pick path cost.",
                TERM_PICK_PATH_COST,
            ),
            (
                "y",
                "BIGINT",
                "Grid row of this node's top-left corner. An input to pick path cost.",
                TERM_PICK_PATH_COST,
            ),
            ("w", "BIGINT", "Width of this node in grid cells.", None),
            ("h", "BIGINT", "Height of this node in grid cells.", None),
            ("row_code", "VARCHAR(50)", "RASB row code, e.g. 'A'.", TERM_BIN_LOCATION),
            (
                "aisle_code",
                "VARCHAR(50)",
                "RASB aisle code, e.g. '01'.",
                TERM_BIN_LOCATION,
            ),
        ],
        owners=[(ACTOR_WAREHOUSE_MANAGER, BUSINESS_OWNER)],
    ),
    DatasetSpec(
        table="app_nwms_wh_layout_node_location",
        description=(
            "The individual bins generated inside a layout node — the finest addressable "
            "unit of storage, and the thing both placement agents ultimately choose "
            "between."
        ),
        domain=DOMAIN_WAREHOUSE_OPS,
        fields=[
            (
                "layout_node_guid",
                "UUID",
                "Parent rack/shelf, whose (x, y) supplies this bin's pick path cost.",
                TERM_PICK_PATH_COST,
            ),
            (
                "location_code",
                "VARCHAR(100)",
                "Row-Aisle-Shelf-Bin code, unique per tenant.",
                TERM_BIN_LOCATION,
            ),
            ("row_code", "VARCHAR(50)", "RASB row component.", TERM_BIN_LOCATION),
            ("aisle_code", "VARCHAR(50)", "RASB aisle component.", TERM_BIN_LOCATION),
            ("shelf_number", "BIGINT", "RASB shelf component.", TERM_BIN_LOCATION),
            ("bin_number", "BIGINT", "RASB bin component.", TERM_BIN_LOCATION),
            (
                "status",
                "VARCHAR(50)",
                "'active' bins are the only ones eligible as placement candidates. Note "
                "that no column records a bin's capacity, so no agent can check whether "
                "a candidate still has room — a pre-existing gap, flagged not patched.",
                None,
            ),
        ],
        owners=[(ACTOR_WAREHOUSE_MANAGER, BUSINESS_OWNER)],
    ),
    DatasetSpec(
        table="app_nwms_order",
        description=(
            "Outbound order headers. Only status = 'shipped' rows represent completed "
            "sales velocity; counting pending/picking/packed orders would overstate "
            "demand. This is the dataset the Market Trend Analyst trust-gates on before "
            "classifying anything."
        ),
        domain=DOMAIN_DEMAND,
        fields=[
            ("order_number", "VARCHAR(100)", "Tenant-unique order reference.", None),
            (
                "channel",
                "VARCHAR(100)",
                "Sales channel the order arrived through.",
                None,
            ),
            (
                "status",
                "VARCHAR(50)",
                "pending, picking, packed, shipped, cancelled. Only 'shipped' counts as a "
                "sale for demand analysis.",
                None,
            ),
            (
                "order_date",
                "TIMESTAMP",
                "When the order was placed; the trailing-window boundary for sales "
                "velocity, and the field this dataset's freshness assertion watches.",
                None,
            ),
        ],
        owners=[(ACTOR_TREND_ANALYST, AI_AGENT)],
    ),
    DatasetSpec(
        table="app_nwms_order_item",
        description=(
            "Order line items. SUM(quantity_picked) grouped by product over a trailing "
            "window is the per-SKU sales velocity the Market Trend Analyst classifies on."
        ),
        domain=DOMAIN_DEMAND,
        fields=[
            ("product_guid", "UUID", "The SKU sold on this line.", TERM_SKU),
            (
                "quantity_requested",
                "BIGINT",
                "Units the customer ordered.",
                None,
            ),
            (
                "quantity_picked",
                "BIGINT",
                "Units actually picked. This, not quantity_requested, is the real sales "
                "signal — a short-pick did not sell.",
                None,
            ),
        ],
        owners=[(ACTOR_TREND_ANALYST, AI_AGENT)],
    ),
    DatasetSpec(
        table="app_nwms_putaway_task",
        description=(
            "First-placement work for stock that has no location yet. The Putaway Planner "
            "Agent fills in the three ai_* / suggested_* fields and deliberately leaves "
            "status at 'pending' so a human still confirms via the existing Assign "
            "Location modal."
        ),
        domain=DOMAIN_WAREHOUSE_OPS,
        fields=[
            ("product_guid", "UUID", "SKU needing placement.", TERM_SKU),
            ("warehouse_guid", "UUID", "Warehouse whose bins are candidates.", None),
            (
                "source",
                "VARCHAR(50)",
                "'inventory_upload' or 'grn_item' — which pipeline produced this task.",
                None,
            ),
            ("quantity", "BIGINT", "Units to place.", None),
            (
                "suggested_location_guid",
                "UUID",
                "Bin proposed by the Putaway Planner Agent, pending human confirmation.",
                TERM_BIN_LOCATION,
            ),
            (
                "ai_confidence",
                "NUMERIC(5,2)",
                "How decisively the suggested bin beat the runner-up, and how much "
                "consolidation/demand signal was available.",
                None,
            ),
            (
                "ai_allocation_rationale",
                "TEXT",
                "Why this bin — pick path cost, consolidation, and demand bias.",
                None,
            ),
            (
                "status",
                "VARCHAR(50)",
                "pending, allocated, stored, completed. An agent suggestion never "
                "advances this past 'pending'.",
                None,
            ),
        ],
        owners=[(ACTOR_PUTAWAY_PLANNER, AI_AGENT)],
    ),
    DatasetSpec(
        table="app_nwms_grn_item",
        description=(
            "Received-goods line items. Carries the same ai_confidence / "
            "ai_allocation_rationale pair as the putaway task, mirrored there by the "
            "Putaway Planner Agent for audit consistency."
        ),
        domain=DOMAIN_INVENTORY,
        fields=[
            ("product_guid", "UUID", "SKU received on this line.", TERM_SKU),
            (
                "batch_number",
                "VARCHAR(100)",
                "Supplier batch reference, when the goods are batch-tracked.",
                None,
            ),
            ("quantity_received", "BIGINT", "Units received.", None),
            (
                "target_location_guid",
                "UUID",
                "Bin this line is destined for.",
                TERM_BIN_LOCATION,
            ),
            (
                "ai_confidence",
                "NUMERIC(5,2)",
                "Mirrored from the linked putaway task.",
                None,
            ),
            (
                "ai_allocation_rationale",
                "TEXT",
                "Mirrored from the linked putaway task.",
                None,
            ),
        ],
        owners=[
            (ACTOR_DATA_ENGINEER, AI_AGENT),
            (ACTOR_PUTAWAY_PLANNER, AI_AGENT),
        ],
    ),
    DatasetSpec(
        table="app_nwms_shuffle_task",
        description=(
            "Relocation work for stock that is already placed but mis-slotted. Written by "
            "the Warehouse Optimization Agent and the terminal output of the agent chain."
        ),
        domain=DOMAIN_WAREHOUSE_OPS,
        fields=[
            ("product_guid", "UUID", "SKU to relocate.", TERM_SKU),
            (
                "from_location_guid",
                "UUID",
                "Bin the stock currently occupies.",
                TERM_BIN_LOCATION,
            ),
            (
                "to_location_guid",
                "UUID",
                "Bin it should move to, chosen by pick path cost against its demand "
                "classification.",
                TERM_BIN_LOCATION,
            ),
            (
                "reason",
                "TEXT",
                "Why this move — typically a demand classification sitting in a "
                "mismatched pick zone.",
                None,
            ),
            ("priority", "VARCHAR(50)", "low, medium, or high.", None),
            (
                "status",
                "VARCHAR(50)",
                "pending until a human marks the physical move done, which is what "
                "flips the product's tag from reslot-candidate to reslot-resolved.",
                None,
            ),
        ],
        owners=[(ACTOR_OPTIMIZATION, AI_AGENT)],
    ),
    DatasetSpec(
        table="app_nwms_entity_hdr",
        description=(
            "Supplier and buyer master records — one table for both sides of a "
            "transaction, discriminated by entity_type. No agent writes here; it is "
            "human-maintained reference data the procurement flow points at."
        ),
        domain=DOMAIN_PROCUREMENT,
        fields=[
            (
                "entity_type",
                "VARCHAR(50)",
                "'SUPPLIER' (who a purchase order is issued to) or 'BUYER' (who an "
                "outbound order ships to — the customer, not the tenant itself).",
                None,
            ),
            ("name", "VARCHAR(255)", "Trading partner name.", None),
            ("address", "TEXT", "Postal address.", None),
            ("phone", "VARCHAR(50)", "Contact phone number.", None),
            ("email", "VARCHAR(255)", "Contact email address.", None),
            (
                "status",
                "VARCHAR(50)",
                "'active' or 'inactive'. Inactive partners stay on file for history "
                "rather than being deleted.",
                None,
            ),
        ],
        owners=[(ACTOR_WAREHOUSE_MANAGER, BUSINESS_OWNER)],
    ),
    DatasetSpec(
        table="app_nwms_purchase_order",
        description=(
            "Purchase order headers — what was ordered from a supplier, and how much of "
            "it has arrived. A PO is an expectation, not an action: finalizing one locks "
            "its lines but creates no stock. Human-authored; only the match outcome "
            "written back onto its lines is machine-authored."
        ),
        domain=DOMAIN_PROCUREMENT,
        fields=[
            ("po_number", "VARCHAR(100)", "Tenant-unique PO reference.", TERM_PURCHASE_ORDER),
            (
                "supplier_entity_guid",
                "UUID",
                "The app_nwms_entity_hdr SUPPLIER this order is issued to.",
                None,
            ),
            ("warehouse_guid", "UUID", "Warehouse the goods are expected into.", None),
            (
                "status",
                "VARCHAR(50)",
                "open, partially_received, or closed. Derived from how much of the PO's "
                "lines have been received — never set by hand.",
                None,
            ),
            (
                "doc_status",
                "VARCHAR(50)",
                "'DRAFT' while lines are still being edited, 'FINAL' once locked. A FINAL "
                "PO is the fixed expectation a goods receipt gets matched against.",
                None,
            ),
        ],
        owners=[(ACTOR_WAREHOUSE_MANAGER, BUSINESS_OWNER)],
    ),
    DatasetSpec(
        table="app_nwms_purchase_order_item",
        description=(
            "Purchase order line items — the per-SKU expectation that 2-way matching "
            "reconciles a goods receipt against. quantity_received accumulates across "
            "every matched receipt, which is what lets one open PO be delivered in "
            "several shipments."
        ),
        domain=DOMAIN_PROCUREMENT,
        fields=[
            ("po_guid", "UUID", "Owning purchase order.", TERM_PURCHASE_ORDER),
            ("product_guid", "UUID", "SKU ordered on this line.", TERM_SKU),
            ("quantity_ordered", "BIGINT", "Units ordered from the supplier.", None),
            (
                "quantity_received",
                "BIGINT",
                "Units received so far, accumulated by the deterministic match on each "
                "linked goods-receipt finalize. The gap against quantity_ordered is what "
                "makes a receipt a variance rather than a clean match.",
                TERM_RECEIVING_VARIANCE,
            ),
        ],
        owners=[(ACTOR_WAREHOUSE_MANAGER, BUSINESS_OWNER)],
    ),
]


def register_datasets(client: DataHubClient, report: Reporter) -> None:
    report.phase("PHASE 1D", "dataset entities (agent_specifications.md §1.1)")
    graph = client._graph

    for spec in DATASETS:
        urn = dataset_urn(spec.table)
        existed = graph.exists(str(urn))

        dataset = Dataset(
            platform=PLATFORM,
            name=spec.table,
            env=ENV,
            description=spec.description,
            subtype="Table",
            schema=[(name, native, desc) for name, native, desc, _ in spec.fields],
            domain=spec.domain,
            owners=[(actor, ownership_type) for actor, ownership_type in spec.owners],
        )

        # Field-level glossary links: this is what lets the Data Engineer Agent
        # map an unknown incoming column onto the right concept by meaning
        # rather than by name similarity.
        linked = 0
        for name, _native, _desc, term in spec.fields:
            if term is not None:
                dataset[name].set_terms([term])
                linked += 1

        client.entities.upsert(dataset)
        report.upserted(
            existed,
            "dataset",
            spec.table,
            f"{len(spec.fields)} fields, {linked} term-linked",
        )


# ---------------------------------------------------------------------------
# Phase 1E — tag taxonomy
# ---------------------------------------------------------------------------

# Colors must match the floor-plan heatmap legend in agent_specifications.md §7
# and .kiro/steering/agent-architecture.md, because the heatmap reads these tags
# to decide what color to paint each shelf.
TAGS: list[tuple[str, str, str, str]] = [
    (
        "trending-up",
        "#2E90FA",
        "blue",
        "Demand rising. Written by the Market Trend Analyst; read by the Putaway Planner "
        "and Warehouse Optimization agents. Replaced on the next Trend Analyst cycle.",
    ),
    (
        "declining-demand",
        "#F04438",
        "red",
        "Demand falling. Written by the Market Trend Analyst; read by the Putaway Planner "
        "and Warehouse Optimization agents. Replaced on the next Trend Analyst cycle.",
    ),
    (
        "stable-demand",
        "#12B76A",
        "green",
        "No significant change. Written by the Market Trend Analyst; read by the Putaway "
        "Planner and Warehouse Optimization agents. Replaced on the next Trend Analyst "
        "cycle.",
    ),
    (
        "reslot-candidate",
        "#F79009",
        "amber",
        "A shuffle task has been generated for this SKU and is pending completion. Written "
        "by the Warehouse Optimization Agent; read by the heatmap and ops UI. Cleared by "
        "that agent on task completion.",
    ),
    (
        "reslot-resolved",
        "#98A2B3",
        "gray",
        "A shuffle task just completed — a brief visual confirmation state. Written by the "
        "Warehouse Optimization Agent; read by the heatmap. Cleared on the next cycle.",
    ),
    (
        "po-quantity-variance",
        "#DC6803",
        "dark amber",
        "A GRN line's SKU was on its linked PO, but the received quantity differed from "
        "what was outstanding. Written by procurement matching (deterministic, not an LLM "
        "agent); read by the heatmap view and ops UI. Not automatically cleared — a human "
        "resolution on the GRN item clears it.",
    ),
    (
        "po-receiving-exception",
        "#B42318",
        "dark red",
        "A GRN line's SKU was not on its linked PO at all, so no stock or putaway work was "
        "created for it. Written by procurement matching (deterministic, not an LLM "
        "agent); read by the heatmap view and ops UI. Not automatically cleared — a human "
        "resolution on the GRN item clears it.",
    ),
]


def create_tags(client: DataHubClient, report: Reporter) -> None:
    report.phase("PHASE 1E", "tag taxonomy (agent_specifications.md §1.4)")
    graph = client._graph

    for name, color, color_name, description in TAGS:
        urn = TagUrn(name)
        existed = graph.exists(str(urn))
        client.entities.upsert(
            Tag(name=name, display_name=name, description=description, color=color)
        )
        report.upserted(existed, "tag", name, f"{color_name} {color}")


# ---------------------------------------------------------------------------
# Phase 2F — native AI Agent Registry
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AgentSpec:
    id: str
    name: str
    description: str
    owner: CorpUserUrn
    domain: DomainUrn
    # Real dataset URNs the agent's spec section says it reads from. Kept as
    # documentation only — NOT passed as consumes_datasets to the Agent SDK
    # helper. Emitting that as upstream lineage produces a dataset -> aiAgent
    # "DownstreamOf" edge that this DataHub version's GraphQL lineage-path
    # resolver cannot resolve (aiAgent is a very new/experimental entity type,
    # not yet fully wired into getBulkEntityLineageV2's path resolution),
    # which throws a server error that Apollo's default error policy turns
    # into a permanently-stuck Lineage tab for app_nwms_product /
    # app_nwms_inventory. Revisit once DataHub ships full aiAgent lineage
    # support.
    consumes: Sequence[str]


AGENTS: list[AgentSpec] = [
    AgentSpec(
        id="ant-wms-data-engineer-agent",
        name="Data Engineer Agent",
        description=(
            "Turns a messy, arbitrary client spreadsheet into clean rows in "
            "app_nwms_product / app_nwms_inventory, grounded against the canonical schema "
            "and glossary stored in DataHub — and leaves a durable, DataHub-visible "
            "record of how and why each mapping decision was made. It proposes the "
            "column mapping with a per-field confidence score instead of requiring a "
            "human to pick every dropdown, and for GRN uploads proposes a resolution for "
            "each unknown-SKU row rather than defaulting every row to 'create new "
            "product'. The existing wizard's human confirmation checkpoint is what its "
            "proposal feeds into; it does not replace that checkpoint."
        ),
        owner=ACTOR_DATA_ENGINEER,
        domain=DOMAIN_INVENTORY,
        consumes=[
            str(dataset_urn("app_nwms_product")),
            str(dataset_urn("app_nwms_inventory")),
            str(dataset_urn("app_nwms_grn_item")),
            str(dataset_urn("app_nwms_wh_layout_node_location")),
        ],
    ),
    AgentSpec(
        id="ant-wms-putaway-planner-agent",
        name="Putaway Planner Agent",
        description=(
            "Suggests a storage location for newly-received or newly-uploaded stock that "
            "has no location yet, populating the suggested_location_guid / ai_confidence "
            "/ ai_allocation_rationale columns that app_nwms_putaway_task and "
            "app_nwms_grn_item already reserve for exactly this. It scores every active "
            "candidate bin by pick path cost, biased by whatever demand-classification "
            "tag the product already carries in DataHub, with a bonus for consolidating "
            "onto a bin already holding the same product. It pre-fills the existing "
            "Assign Location action rather than replacing it: the task stays 'pending' "
            "for a human to confirm."
        ),
        owner=ACTOR_PUTAWAY_PLANNER,
        domain=DOMAIN_WAREHOUSE_OPS,
        consumes=[
            str(dataset_urn("app_nwms_putaway_task")),
            str(dataset_urn("app_nwms_wh_layout_node")),
            str(dataset_urn("app_nwms_wh_layout_node_location")),
            str(dataset_urn("app_nwms_inventory")),
            str(dataset_urn("app_nwms_product")),
        ],
    ),
    AgentSpec(
        id="ant-wms-market-trend-analyst",
        name="Market Trend Analyst",
        description=(
            "Classifies each SKU's demand trajectory using internal sales data whose "
            "trustworthiness is checked against DataHub first, combined with an external "
            "market signal — and persists the verdict back into the catalog. It discovers "
            "the right dataset by searching DataHub rather than hardcoding table names, "
            "then inspects that dataset's freshness, ownership and existing quality "
            "findings before querying it; if the source is stale or previously flagged it "
            "marks the cycle low-confidence instead of proceeding as though the data were "
            "fine. It clears its previous cycle's tags before applying new ones."
        ),
        owner=ACTOR_TREND_ANALYST,
        domain=DOMAIN_DEMAND,
        consumes=[
            str(dataset_urn("app_nwms_order")),
            str(dataset_urn("app_nwms_order_item")),
            str(dataset_urn("app_nwms_product")),
        ],
    ),
    AgentSpec(
        id="ant-wms-warehouse-optimization-agent",
        name="Warehouse Optimization Agent",
        description=(
            "Turns demand classifications into concrete relocation tasks for stock that is "
            "already placed, while explicitly checking that the classification it is "
            "acting on was not built on data that has since gone stale. For each tagged "
            "product it walks the tag's lineage back to the dataset the Trend Analyst "
            "used and skips the tag if that source has been updated or re-flagged since. "
            "It then scores whether the stock is mis-slotted — declining-demand sitting "
            "in a fast-pick zone, trending-up stuck in a slow one — writes a shuffle "
            "task, and applies reslot-candidate, completing the lineage chain from raw "
            "upload to relocation recommendation."
        ),
        owner=ACTOR_OPTIMIZATION,
        domain=DOMAIN_WAREHOUSE_OPS,
        consumes=[
            str(dataset_urn("app_nwms_product")),
            str(dataset_urn("app_nwms_inventory")),
            str(dataset_urn("app_nwms_wh_layout_node")),
            str(dataset_urn("app_nwms_shuffle_task")),
        ],
    ),
]


def _agent_registry_available(client: DataHubClient) -> tuple[bool, str]:
    """Check both prerequisites for phase 2F, cheapest first.

    Returns (available, reason_if_not).
    """
    try:
        import datahub.api.entities.agent.agent  # noqa: F401
    except ImportError:
        from datahub._version import __version__ as sdk_version

        return False, (
            f"acryl-datahub {sdk_version} has no datahub.api.entities.agent "
            "(added in 1.6.0.16). Our datahub-agent-context dependency pins "
            "acryl-datahub==1.6.0.6, so the Agent class is unavailable."
        )

    # The SDK can build the aspects, but GMS has to know the entity type or the
    # emit fails mid-run.
    try:
        response = client._graph._session.get(
            f"{settings.datahub_gms_url.rstrip('/')}/openapi/v3/entity/aiagent/"
            "urn%3Ali%3AaiAgent%3Aprobe"
        )
    except Exception as exc:  # network/transport problem, not a capability answer
        return False, f"could not probe the server for the aiAgent entity type: {exc}"

    if response.status_code == 400 and "EntityRegistry" in response.text:
        return False, (
            "this DataHub server has no aiAgent entity type in its EntityRegistry. "
            "Verified absent on both quickstart v1.5.0.6 and the v1.6.0 stable "
            "channel (`datahub docker quickstart --version stable`) as of "
            "2026-07-30 — it isn't in any tagged OSS release yet, only "
            "(possibly) on the unreleased master branch."
        )
    return True, ""


def register_agents(client: DataHubClient, report: Reporter) -> None:
    report.phase(
        "PHASE 2F", "AI Agent Registry (agent_specifications.md §2, §4, §5, §6)"
    )

    available, reason = _agent_registry_available(client)
    if not available:
        for spec in AGENTS:
            report.skipped_entity("ai agent", spec.name, "registry unavailable")
        report.note(f"Reason: {reason}")
        report.note(
            "Nothing else in this script depends on phase 2F. This is no longer a "
            "version/pin problem — acryl-datahub>=1.6.0.16 is installed and the "
            "server is on v1.6.0 stable; the aiAgent entity type just isn't in any "
            "tagged OSS release yet. Re-run once one ships it (or point quickstart "
            "at the unreleased master branch via --version quickstart)."
        )
        return

    from datahub.api.entities.agent.agent import Agent, AgentOwner
    from datahub.metadata.schema_classes import AIAgentSourceTypeClass

    graph = client._graph
    for spec in AGENTS:
        agent = Agent(
            id=spec.id,
            name=spec.name,
            description=spec.description,
            # These are agents we build and run ourselves, not third-party
            # integrations catalogued from outside — NATIVE, not EXTERNAL.
            source_type=AIAgentSourceTypeClass.NATIVE,
            platform="google-adk",
            domain=str(spec.domain),
            owners=[AgentOwner(id=str(spec.owner), type=str(OWNERSHIP_TYPE_AI_AGENT))],
        )
        existed = graph.exists(agent.urn)
        agent.emit(graph)
        report.upserted(
            existed,
            "ai agent",
            spec.name,
            "no dataset lineage (see AgentSpec.consumes comment)",
        )


# ---------------------------------------------------------------------------
# Phase 2G — data product
# ---------------------------------------------------------------------------

DATA_PRODUCT_DESCRIPTION = """\
# Ant WMS

An AI-powered warehouse management system for micro-warehouses and 3PL startups,
built around four agents that hand off to each other **only** through DataHub —
never by reading one another's Postgres rows.

The **Data Engineer Agent** turns a messy client spreadsheet into clean rows in
`app_nwms_product` / `app_nwms_inventory`, writing column-level lineage and a
findings document back to the catalog. The unlocated stock that produces then
triggers the **Putaway Planner Agent**, which reads whatever demand-classification
tag the product already carries here, scores candidate bins by pick path cost,
and writes back a suggested location with a confidence score and rationale. On
its own cycle the **Market Trend Analyst** searches this catalog for the right
sales dataset, trust-gates on its freshness before querying it, and writes a
`trending-up` / `declining-demand` / `stable-demand` tag plus rationale onto each
product. That tag write triggers the **Warehouse Optimization Agent**, which walks
the tag's lineage back to confirm the source data has not gone stale, then emits a
shuffle task and a `reslot-candidate` tag — closing a chain that is walkable in one
graph from raw upload to relocation recommendation.

Every arrow in that chain is a DataHub read of another agent's DataHub write. The
tag taxonomy in this catalog is the inter-agent contract; the glossary is the
grounding reference that stops the Data Engineer Agent mapping an ambiguous column
onto a same-ish-sounding concept.
"""


def create_data_product(client: DataHubClient, report: Reporter) -> None:
    report.phase("PHASE 2G", "data product bundling every dataset")

    from datahub.api.entities.dataproduct.dataproduct import DataProduct

    graph = client._graph
    existed = graph.exists(DATA_PRODUCT_URN)

    assets = [str(dataset_urn(spec.table)) for spec in DATASETS]
    product = DataProduct(
        id="ant-wms",
        display_name="Ant WMS",
        description=DATA_PRODUCT_DESCRIPTION,
        domain=str(DOMAIN_WAREHOUSE_OPS),
        assets=assets,
        owners=[str(ACTOR_WAREHOUSE_MANAGER)],
    )

    # upsert=True routes through the patch builder, which requires the entity to
    # already exist; the wholesale form is correct on first create.
    for mcp in product.generate_mcp(upsert=existed):
        graph.emit_mcp(mcp)

    report.upserted(existed, "data product", "Ant WMS", f"{len(assets)} datasets")


# ---------------------------------------------------------------------------
# Phase 2H — deliberately failing freshness assertion
# ---------------------------------------------------------------------------


def create_freshness_assertion(client: DataHubClient, report: Reporter) -> None:
    report.phase("PHASE 2H", "freshness assertion on app_nwms_order, left failing")

    from datahub.api.entities.assertion.freshness_assertion import (
        FixedIntervalFreshnessAssertion,
    )

    graph = client._graph
    order_urn = str(dataset_urn("app_nwms_order"))
    assertion_urn = str(AssertionUrn(ORDER_FRESHNESS_ASSERTION_ID))

    # Passing an explicit id pins the URN. Without it the SDK derives a guid from
    # (entity, type, id_raw), which is also deterministic — but a hand-chosen id
    # is what the Market Trend Analyst's trust gate will look up by name.
    assertion = FixedIntervalFreshnessAssertion(
        type="freshness",
        id=ORDER_FRESHNESS_ASSERTION_ID,
        entity=order_urn,
        # A 6-hour window against a demo dataset whose order_date values are days
        # old: this assertion is stale by construction, not by accident.
        lookback_interval="6h",
        last_modified_field="order_date",
        description=(
            "app_nwms_order must have received a new order within the last 6 hours. "
            "The Market Trend Analyst checks this assertion before trusting the sales "
            "velocity it computes from this table; a failing result means the cycle is "
            "marked low-confidence rather than proceeding as though the data were fine."
        ),
    )

    existed = graph.exists(assertion_urn)
    graph.emit_mcp(
        MetadataChangeProposalWrapper(
            entityUrn=assertion_urn,
            aspect=assertion.get_assertion_info_aspect(),
        )
    )
    report.upserted(existed, "assertion", ORDER_FRESHNESS_ASSERTION_ID, "6h freshness")

    # The failing *result* lives in assertionRunEvent, a timeseries aspect —
    # emitting it blindly on every run would append a new datapoint each time.
    # So check for an existing result first and leave it alone if there is one.
    if _has_assertion_result(client, assertion_urn):
        report.skipped_entity(
            "assertion result",
            ORDER_FRESHNESS_ASSERTION_ID,
            "already has a recorded result, left untouched",
        )
        return

    now = int(time.time() * 1000)
    graph.emit_mcp(
        MetadataChangeProposalWrapper(
            entityUrn=assertion_urn,
            aspect=models.AssertionRunEventClass(
                timestampMillis=now,
                runId=f"{ORDER_FRESHNESS_ASSERTION_ID}-bootstrap-seed",
                messageId=f"{ORDER_FRESHNESS_ASSERTION_ID}-bootstrap-seed",
                asserteeUrn=order_urn,
                assertionUrn=assertion_urn,
                status=models.AssertionRunStatusClass.COMPLETE,
                result=models.AssertionResultClass(
                    type=models.AssertionResultTypeClass.FAILURE,
                    nativeResults={
                        "reason": "no new orders within the 6h freshness window",
                        "seeded_by": "app.scripts.bootstrap_datahub",
                    },
                ),
            ),
        )
    )
    report.created_entity(
        "assertion result",
        ORDER_FRESHNESS_ASSERTION_ID,
        "FAILURE — the trust gate now has something real to fail against",
    )


def _has_assertion_result(client: DataHubClient, assertion_urn: str) -> bool:
    """True if this assertion already has at least one recorded run event."""
    try:
        existing = client._graph.get_timeseries_values(
            entity_urn=assertion_urn,
            aspect_type=models.AssertionRunEventClass,
            filter={},
            limit=1,
        )
    except Exception:
        # A query failure is not evidence of absence, but re-seeding one extra
        # run event is harmless next to crashing the bootstrap.
        return False
    return bool(existing)


# ---------------------------------------------------------------------------
# Phase 2I — Institutional Knowledge documents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DocumentSpec:
    id: str
    title: str
    table: str
    text: str


DOCUMENTS: list[DocumentSpec] = [
    DocumentSpec(
        id="ant-wms-app-nwms-product-agents",
        title="Which agents touch app_nwms_product, and why",
        table="app_nwms_product",
        text="""\
# app_nwms_product — the agent chain's busiest table

This is the SKU master: one row per product a tenant sells. It is also the single
entity that three of the four Ant WMS agents write metadata onto, which makes it
the best place to see the hand-off pattern the whole system is built around.

## Who writes here

**Data Engineer Agent** creates the rows. When a client uploads a spreadsheet with
columns nobody has seen before, this agent reads the field descriptions and
glossary terms attached to this very dataset and uses them to decide that
`"Qty On Hnd"` means `quantity_on_hand` and not something that merely sounds
similar. It then writes column-level lineage from the raw upload to here, plus a
findings document recording what it auto-mapped, what a human corrected, and what
it rejected.

**Market Trend Analyst** tags the rows. Every cycle it classifies each SKU's
demand trajectory as `trending-up`, `declining-demand`, or `stable-demand`, clears
last cycle's tag first, and attaches a short rationale. The tag on this entity is
the authoritative copy of that verdict; the `demand_classification` column mirrors
it so the UI has something to render.

**Putaway Planner Agent** attaches placement rationale. When new stock arrives it
reads this product's demand tag — from DataHub, not from the Postgres column, so
the hand-off stays inside the catalog — to bias its bin choice toward a fast-pick
zone for rising demand or a back zone for falling demand.

## Who reads here

**Warehouse Optimization Agent** reads the demand tag, then walks its lineage back
to check the sales data behind it has not gone stale since the tag was written. If
it has, that tag gets skipped this cycle rather than acted on. Only still-trusted
tags produce relocation tasks.

## Why this matters

No agent in this chain reads another agent's output from Postgres. Every arrow is
a DataHub read of a DataHub write, which is exactly why the tags, terms and
lineage on this page are load-bearing rather than decorative.
""",
    ),
    DocumentSpec(
        id="ant-wms-app-nwms-inventory-agents",
        title="Which agents touch app_nwms_inventory, and why",
        table="app_nwms_inventory",
        text="""\
# app_nwms_inventory — where the chain gets its trigger

One row per (product, batch, location) with a quantity on hand. The important
detail is what a *null* `layout_node_location_guid` means: stock that has been
received but not yet put away. That null is a trigger condition, not a data
quality problem.

## Who writes here

**Data Engineer Agent** creates the rows on commit of an inventory upload,
deliberately unlocated. Each unlocated row also produces an `app_nwms_putaway_task`
for staff to action. The agent writes lineage from the raw upload to this dataset,
one edge per mapped column, so you can trace any quantity here back to the cell in
the spreadsheet it came from.

## Who reads here

**Putaway Planner Agent** reads existing rows for the same product to find out
whether it is already stored somewhere, and scores bins that already hold it
higher — consolidating one SKU rather than scattering it across the floor.

**Warehouse Optimization Agent** reads `layout_node_location_guid` to learn where a
tagged product physically sits, computes that location's pick path cost from its
parent rack's grid coordinates, and reads `last_movement_date` to derive how long
the stock has sat untouched. A `declining-demand` SKU in a low-cost fast-pick zone
is exactly the mis-slotting it exists to catch.

**Floor-plan heatmap** joins this table's locations against the demand and reslot
tags in DataHub to colour each shelf. The geometry comes from Postgres; every
colour on the map comes from this catalog.

## A gap worth knowing about

No table anywhere records a storage location's capacity. Neither the agents nor the
existing manual "Assign Location" flow can check whether a suggested bin actually
has room before stock is assigned to it. This is flagged deliberately rather than
quietly worked around — closing it means a schema decision about where
committed-quantity gets tracked.
""",
    ),
]


def attach_documents(client: DataHubClient, report: Reporter) -> None:
    report.phase("PHASE 2I", "Institutional Knowledge documents")
    graph = client._graph

    for spec in DOCUMENTS:
        urn = f"urn:li:document:{spec.id}"
        existed = graph.exists(urn)
        client.entities.upsert(
            Document.create_document(
                id=spec.id,
                title=spec.title,
                text=spec.text,
                subtype="Reference",
                related_assets=[str(dataset_urn(spec.table))],
                owners=[str(ACTOR_WAREHOUSE_MANAGER)],
            )
        )
        report.upserted(existed, "document", spec.title, f"on {spec.table}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

PHASES: list[tuple[str, object]] = [
    ("1A", create_domains),
    ("1B", create_glossary),
    ("1C", create_ownership_model),
    ("1D", register_datasets),
    ("1E", create_tags),
    ("2F", register_agents),
    ("2G", create_data_product),
    ("2H", create_freshness_assertion),
    ("2I", attach_documents),
]


def main() -> None:
    print("Ant WMS — DataHub bootstrap")
    print(f"Target: {settings.datahub_gms_url}")
    print(f"Auth:   {'personal access token' if settings.datahub_pat else 'none'}")

    client = build_client()
    client.test_connection()

    report = Reporter()
    for _label, phase in PHASES:
        phase(client, report)  # type: ignore[operator]

    print()
    print("=== SUMMARY")
    print(f"  created                 {report.created}")
    print(f"  existed, updated        {report.updated}")
    print(f"  skipped                 {report.skipped}")
    print()
    print(
        "Re-running is safe: every URN above is hand-chosen and deterministic, so a "
        "second run updates the same entities rather than creating new ones."
    )


if __name__ == "__main__":
    main()
