"""Deterministic DataHub writes for a committed GRN import.

The *writing* half of the GRN Data Engineer Agent (agent_specifications.md §2
step 8), and the counterpart to `datahub_import_publisher.py`. Deliberately not
agent code: an LLM proposed the mapping and a human confirmed it, and what
happens from here is mechanical. Every URN it emits is derived from
(tenant, job), so re-committing the same job updates the same entities rather
than growing the catalog.

What it writes, all after the Postgres commit has already succeeded:

* the raw upload as a first-class dataset entity, `raw_upload.<tenant>.<job>`,
  with the file's real columns as its schema fields;
* column-level lineage from that upload into `app_nwms_grn_item`;
* a findings document on the raw upload recording the mapping, the quality
  findings and the match outcome — this is what a later import reads back to
  reuse a confirmed mapping;
* ownership: the Data Engineer Agent as technical owner, the confirming human as
  approver.

Two deliberate divergences from the inventory publisher, both consequences of
this pipeline's shape rather than stylistic choices:

1. **Lineage is written here, directly.** The inventory import routes its
   lineage through a generated transform's process entity (§3), so emitting an
   edge from its publisher too would leave the graph showing both a one-hop and
   a two-hop path for the same data. There is no code-generation step on the GRN
   path, so a direct edge is the only edge — leaving it out would leave the
   upload catalogued but disconnected.
2. **The lineage write merges with what is already on the target.**
   `app_nwms_grn_item` is a shared canonical table that *every* GRN import feeds.
   `UpstreamLineageClass` is a whole-aspect overwrite, so emitting only this
   job's upstream would silently delete every earlier upload's edge — the same
   clobbering class of bug as Log-6, on a different aspect. Existing upstreams
   are read back and preserved, and this job's own edge is replaced rather than
   duplicated on a re-commit.

The raw MCP emission (rather than `client.lineage.add_lineage()`) is the same
call this project already settled on in `DataHubProcurementPublisher`: the
convenience wrapper has no audit-timestamp parameter and always writes
`auditStamp.time=0`, which has had to be fixed twice already (Log-5, Log-6).

Not tied to a database table, so it sits outside the `app_nwms_<table>_service.py`
naming convention, like `storage_service.py`.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Optional

from datahub.emitter.mcp import MetadataChangeProposalWrapper
from datahub.metadata import schema_classes as models
from datahub.sdk.dataset import Dataset
from datahub.sdk.document import Document

from app.agents.datahub_client import (
    ACTOR_DATA_ENGINEER,
    DOMAIN_PROCUREMENT,
    ENV,
    OWNERSHIP_TYPE_AI_AGENT,
    RAW_UPLOAD_PLATFORM,
    build_client,
    dataset_urn,
    raw_upload_dataset_name,
    raw_upload_dataset_urn,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from datahub.sdk.main_client import DataHubClient

logger = logging.getLogger(__name__)

# The canonical table every mapped GRN column ultimately lands in.
GRN_ITEM_TABLE = "app_nwms_grn_item"
PRODUCT_TABLE = "app_nwms_product"


@dataclass(frozen=True)
class CanonicalTarget:
    """Where one canonical field actually lands, for the lineage edge."""

    table: str
    field: str
    native_type: str


# The GRN wizard's canonical fields, resolved to the real dataset + column the
# committed rows land in. Two of them resolve to a *foreign key* rather than to a
# column named after themselves, which is exactly why this table exists: a `sku`
# string never reaches app_nwms_grn_item, and lineage that claimed it did would
# be wrong about where the data went.
CANONICAL_TARGETS: dict[str, CanonicalTarget] = {
    "sku": CanonicalTarget(GRN_ITEM_TABLE, "product_guid", "UUID"),
    "batch_number": CanonicalTarget(GRN_ITEM_TABLE, "batch_number", "VARCHAR(100)"),
    "expiration_date": CanonicalTarget(GRN_ITEM_TABLE, "expiration_date", "TIMESTAMP"),
    "quantity_received": CanonicalTarget(
        GRN_ITEM_TABLE, "quantity_received", "BIGINT"
    ),
    "location_code": CanonicalTarget(
        GRN_ITEM_TABLE, "target_location_guid", "UUID"
    ),
    # The one field that does not feed the receipt line at all: it is consulted
    # only when an unknown SKU is created, so it lands on the product.
    "product_name": CanonicalTarget(PRODUCT_TABLE, "name", "VARCHAR(255)"),
}


@dataclass
class GrnPublishResult:
    """What the service records on the job so a catalog failure is visible."""

    status: str
    raw_dataset_urn: Optional[str] = None
    document_urn: Optional[str] = None
    lineage_edges: int = 0
    lineage_targets: list[str] = field(default_factory=list)
    error: Optional[str] = None

    def as_findings(self) -> dict[str, Any]:
        summary: dict[str, Any] = {
            "status": self.status,
            "raw_dataset_urn": self.raw_dataset_urn,
            "document_urn": self.document_urn,
            "lineage_edges": self.lineage_edges,
            "lineage_targets": self.lineage_targets,
        }
        if self.error:
            summary["error"] = self.error
        return summary


def _document_id(job_guid: uuid.UUID | str) -> str:
    return f"ant-wms-grn-import-findings-{job_guid}"


def _match_section(match_summary: dict[str, Any] | None) -> list[str]:
    """The three-outcome split, or an explicit statement that no match ran.

    Spelled out either way. "No PO was linked" and "a PO was linked and every
    line matched" produce identical stock, and a reader six months later cannot
    tell them apart from the row counts alone.
    """
    if not match_summary:
        return [
            "",
            "## Purchase order matching",
            "",
            "No purchase order was linked to this upload, so no 2-way match ran "
            "and every valid line produced stock. This is a supported off-PO "
            "receipt, not a skipped check.",
        ]
    return [
        "",
        "## Purchase order matching",
        "",
        f"- Lines matched: **{match_summary.get('matched_count', 0)}**",
        f"- Lines with a quantity variance: **{match_summary.get('variance_count', 0)}**",
        f"- Receiving exceptions held back: **{match_summary.get('exception_count', 0)}**",
        f"- Purchase order status after this receipt: **{match_summary.get('po_status', 'unknown')}**",
        "",
        "Only matched and quantity-variance lines produced an Inventory row and a "
        "putaway task. A receiving exception is a SKU that is not on the linked "
        "purchase order at all; it is held for a human and never becomes stock.",
    ]


def _findings_markdown(
    *,
    filename: str,
    tenant_guid: uuid.UUID | str,
    job_guid: uuid.UUID | str,
    grn_number: str | None,
    po_number: str | None,
    mapping: dict[str, str | None],
    findings: dict[str, Any],
    counters: dict[str, int],
    match_summary: dict[str, Any] | None,
    approver_label: str,
) -> str:
    """The narrative a later import reads back to reuse this mapping.

    Written for two audiences at once: a human browsing the catalog, and the next
    run of the GRN Data Engineer Agent, which finds this document through
    `get_entities` on the raw upload and treats a confirmed mapping here as
    outranking its own fresh guess. That is why the mapping table is spelled out
    column by column rather than summarised.
    """
    mapped = {column: target for column, target in mapping.items() if target}
    ignored = [column for column, target in mapping.items() if not target]

    lines = [
        f"# GRN import findings — {filename}",
        "",
        "Produced by the **GRN Data Engineer Agent** and confirmed by "
        f"{approver_label} before commit.",
        "",
        f"- Tenant: `{tenant_guid}`",
        f"- Import job: `{job_guid}`",
        f"- Source file: `{filename}`",
        f"- Goods receipt: `{grn_number or 'not recorded'}`",
        f"- Linked purchase order: `{po_number or 'none'}`",
        "",
        "## Confirmed column mapping",
        "",
        "| Raw column | Canonical field | Lands in |",
        "|---|---|---|",
    ]
    for column, target in sorted(mapped.items(), key=lambda item: item[1] or ""):
        destination = CANONICAL_TARGETS.get(target or "")
        where = f"`{destination.table}.{destination.field}`" if destination else "—"
        lines.append(f"| `{column}` | `{target}` | {where} |")

    if ignored:
        lines += [
            "",
            "Columns left unmapped by the human reviewer: "
            + ", ".join(f"`{column}`" for column in sorted(ignored))
            + ".",
        ]

    lines += [
        "",
        "## Data quality findings",
        "",
        f"- Rows read: **{findings.get('total_rows', 0)}**",
        f"- Rows that passed every check: **{findings.get('valid_rows', 0)}**",
        f"- Rows rejected: **{findings.get('invalid_rows', 0)}**",
        f"- Rows carrying a warning: **{findings.get('warning_rows', 0)}**",
    ]

    issues = findings.get("issues") or []
    if issues:
        lines += ["", "The first issues found, as reported to the reviewer:", ""]
        for issue in issues[:15]:
            lines.append(
                f"- row {issue.get('row')} — *{issue.get('severity')}* — {issue.get('issue')}"
            )
        if findings.get("issues_truncated"):
            lines.append("- …further issues were truncated in the wizard's report.")
    else:
        lines += ["", "No row-level issues were found."]

    lines += [
        "",
        "## What was committed",
        "",
        f"- Goods-receipt lines created: **{counters.get('items_created', 0)}**",
        f"- Rows skipped: **{counters.get('skipped_count', 0)}**",
        f"- Products created from unknown SKUs: **{counters.get('products_created', 0)}**",
    ]

    lines += _match_section(match_summary)
    lines += [
        "",
        f"Lineage from this upload runs directly into `{GRN_ITEM_TABLE}`, one "
        "column-level edge per mapped column.",
        "",
    ]
    return "\n".join(lines)


class DataHubGrnImportPublisher:
    """Writes one committed GRN import into DataHub.

    The client is built lazily so that importing this module — and therefore the
    GRN import-job service — never opens a connection. Tests inject a fake client
    and assert on the calls it received.
    """

    def __init__(self, client: "DataHubClient | None" = None) -> None:
        self._client = client

    @property
    def client(self) -> "DataHubClient":
        if self._client is None:
            self._client = build_client()
        return self._client

    # -- the one public entry point ----------------------------------------

    def publish_import(
        self,
        *,
        tenant_guid: uuid.UUID | str,
        job_guid: uuid.UUID | str,
        filename: str,
        headers: list[str],
        mapping: dict[str, str | None],
        findings: dict[str, Any],
        counters: dict[str, int],
        grn_number: str | None = None,
        po_number: str | None = None,
        match_summary: dict[str, Any] | None = None,
        approver_urn: str | None = None,
        approver_label: str | None = None,
    ) -> GrnPublishResult:
        """Register the upload, its lineage and its findings.

        Synchronous — the DataHub SDK is `requests`-based, so the caller runs this
        off the event loop.
        """
        raw_urn = raw_upload_dataset_urn(tenant_guid, job_guid)
        label = approver_label or "the confirming user"

        self._register_raw_upload(
            raw_urn=raw_urn,
            tenant_guid=tenant_guid,
            job_guid=job_guid,
            filename=filename,
            headers=headers,
            mapping=mapping,
            findings=findings,
            counters=counters,
            grn_number=grn_number,
            po_number=po_number,
            match_summary=match_summary,
            approver_urn=approver_urn,
            approver_label=label,
        )

        edges, targets = self._write_lineage(raw_urn=str(raw_urn), mapping=mapping)

        document_urn = self._attach_findings_document(
            raw_urn=str(raw_urn),
            tenant_guid=tenant_guid,
            job_guid=job_guid,
            filename=filename,
            grn_number=grn_number,
            po_number=po_number,
            mapping=mapping,
            findings=findings,
            counters=counters,
            match_summary=match_summary,
            approver_urn=approver_urn,
            approver_label=label,
        )

        logger.info(
            "Published GRN import %s to DataHub: %s (%d lineage edges)",
            job_guid,
            raw_urn,
            edges,
        )
        return GrnPublishResult(
            status="ok",
            raw_dataset_urn=str(raw_urn),
            document_urn=document_urn,
            lineage_edges=edges,
            lineage_targets=targets,
        )

    # -- step 2: register the raw upload ------------------------------------

    def _register_raw_upload(
        self,
        *,
        raw_urn,
        tenant_guid,
        job_guid,
        filename: str,
        headers: list[str],
        mapping: dict[str, str | None],
        findings: dict[str, Any],
        counters: dict[str, int],
        grn_number: str | None,
        po_number: str | None,
        match_summary: dict[str, Any] | None,
        approver_urn: str | None,
        approver_label: str,
    ) -> None:
        mapped = {column: target for column, target in mapping.items() if target}

        # Each raw column becomes a schema field described by where it landed, so
        # the entity explains itself in the UI without opening the document.
        schema_fields: list[tuple[str, str, str]] = []
        for header in headers:
            target = mapping.get(header)
            destination = CANONICAL_TARGETS.get(target or "")
            if destination:
                schema_fields.append(
                    (
                        header,
                        destination.native_type,
                        f"Mapped to {destination.table}.{destination.field} "
                        f"(canonical field '{target}').",
                    )
                )
            else:
                schema_fields.append(
                    (header, "STRING", "Present in the source file but not mapped.")
                )

        owners: list[tuple[Any, Any]] = [(ACTOR_DATA_ENGINEER, OWNERSHIP_TYPE_AI_AGENT)]
        if approver_urn:
            self._ensure_actor(approver_urn, approver_label)
            # DataHub has no first-class "approver" ownership type; DATA_STEWARD is
            # the closest standard one and carries the right meaning — the human
            # accountable for this data being correct.
            owners.append((approver_urn, models.OwnershipTypeClass.DATA_STEWARD))

        custom_properties = {
            "tenant_guid": str(tenant_guid),
            "import_job_guid": str(job_guid),
            # What distinguishes this upload from an inventory one in a search
            # that returns both. The GRN agent filters on it to prefer a prior
            # goods-receipt mapping over a prior inventory mapping.
            "import_kind": "grn",
            "source_filename": filename,
            # Machine-readable copy of the mapping. This is the key a later
            # import's agent reads to reuse a confirmed mapping rather than
            # re-deriving it from column names.
            "mapping_json": json.dumps(mapped, sort_keys=True),
            "unmapped_columns": json.dumps(
                sorted(column for column in headers if not mapping.get(column))
            ),
            "rows_total": str(findings.get("total_rows", 0)),
            "rows_valid": str(findings.get("valid_rows", 0)),
            "rows_invalid": str(findings.get("invalid_rows", 0)),
            "items_created": str(counters.get("items_created", 0)),
            "grn_number": grn_number or "",
            "po_number": po_number or "",
            "confirmed_by": approver_label,
            "produced_by_agent": str(ACTOR_DATA_ENGINEER),
        }
        if match_summary:
            custom_properties["match_summary"] = json.dumps(
                match_summary, sort_keys=True
            )

        dataset = Dataset(
            platform=RAW_UPLOAD_PLATFORM,
            name=raw_upload_dataset_name(tenant_guid, job_guid),
            env=ENV,
            display_name=filename,
            description=(
                f"Raw goods-receipt upload `{filename}`, staged for GRN import job "
                f"`{job_guid}`"
                + (f" and committed as `{grn_number}`" if grn_number else "")
                + (f" against purchase order `{po_number}`" if po_number else "")
                + ".\n\n"
                "Registered by the GRN Data Engineer Agent. The confirmed column "
                "mapping for this file was:\n\n"
                + (
                    "\n".join(
                        f"- `{column}` → `{target}`"
                        for column, target in sorted(mapped.items(), key=lambda i: i[1] or "")
                    )
                    or "- (no columns were mapped)"
                )
                + f"\n\nLineage runs directly into `{GRN_ITEM_TABLE}`."
            ),
            subtype="Upload",
            domain=DOMAIN_PROCUREMENT,
            owners=owners,
            schema=schema_fields,
            custom_properties=custom_properties,
        )
        self.client.entities.upsert(dataset)

    def _ensure_actor(self, urn: str, display_name: str) -> None:
        """Give the confirming human a corpuser entity so ownership renders as a
        person rather than a bare URN."""
        try:
            self.client._graph.emit_mcp(
                MetadataChangeProposalWrapper(
                    entityUrn=urn,
                    aspect=models.CorpUserInfoClass(active=True, displayName=display_name),
                )
            )
        except Exception:  # noqa: BLE001 - cosmetic only, never worth failing over
            logger.warning("Could not register corpuser %s", urn, exc_info=True)

    # -- lineage: raw upload -> app_nwms_grn_item ---------------------------

    def _existing_upstreams(self, downstream_urn: str, raw_urn: str) -> tuple[list, list]:
        """Every upstream already on the target *except* this job's own.

        `app_nwms_grn_item` is fed by every GRN import this tenant has ever run,
        and `UpstreamLineageClass` is a whole-aspect overwrite — emitting only
        this job's edge would delete all of theirs. This job's own entries are
        excluded so a re-commit replaces them rather than duplicating them.

        A read failure degrades to "no existing upstreams" rather than aborting:
        a fresh table has no aspect to read, and that is indistinguishable from a
        transient read error at this level. The write is the point.
        """
        try:
            existing = self.client._graph.get_aspect(
                entity_urn=downstream_urn,
                aspect_type=models.UpstreamLineageClass,
            )
        except Exception as exc:  # noqa: BLE001 - see docstring
            logger.debug("Could not read existing lineage for %s: %s", downstream_urn, exc)
            return [], []

        if existing is None:
            return [], []

        upstreams = [
            upstream
            for upstream in (existing.upstreams or [])
            if str(upstream.dataset) != raw_urn
        ]
        fine_grained = [
            lineage
            for lineage in (getattr(existing, "fineGrainedLineages", None) or [])
            if not any(raw_urn in str(field) for field in (lineage.upstreams or []))
        ]
        return upstreams, fine_grained

    def _write_lineage(
        self, *, raw_urn: str, mapping: dict[str, str | None]
    ) -> tuple[int, list[str]]:
        """One column-level edge per mapped column, merged onto the target.

        `product_name` is skipped deliberately: it feeds `app_nwms_product`, not
        the receipt line, and only on the rows where an unknown SKU was created.
        Drawing it as an edge into `app_nwms_grn_item` would be a claim about
        where the data went that is simply false.
        """
        resolved = [
            (column, CANONICAL_TARGETS[target])
            for column, target in mapping.items()
            if target and target in CANONICAL_TARGETS
            and CANONICAL_TARGETS[target].table == GRN_ITEM_TABLE
        ]
        if not resolved:
            return 0, []

        downstream_urn = str(dataset_urn(GRN_ITEM_TABLE))
        upstreams, fine_grained = self._existing_upstreams(downstream_urn, raw_urn)
        now_ms = int(time.time() * 1000)
        audit_stamp = models.AuditStampClass(
            time=now_ms, actor=str(ACTOR_DATA_ENGINEER)
        )

        upstreams.append(
            models.UpstreamClass(
                dataset=raw_urn,
                type=models.DatasetLineageTypeClass.TRANSFORMED,
                auditStamp=audit_stamp,
            )
        )
        for column, target in resolved:
            fine_grained.append(
                models.FineGrainedLineageClass(
                    upstreamType=models.FineGrainedLineageUpstreamTypeClass.FIELD_SET,
                    downstreamType=models.FineGrainedLineageDownstreamTypeClass.FIELD_SET,
                    upstreams=[f"urn:li:schemaField:({raw_urn},{column})"],
                    downstreams=[
                        f"urn:li:schemaField:({downstream_urn},{target.field})"
                    ],
                )
            )

        self.client._graph.emit_mcp(
            MetadataChangeProposalWrapper(
                entityUrn=downstream_urn,
                aspect=models.UpstreamLineageClass(
                    upstreams=upstreams, fineGrainedLineages=fine_grained
                ),
            )
        )
        return len(resolved), [GRN_ITEM_TABLE]

    # -- step 8: findings document ------------------------------------------

    def _attach_findings_document(
        self,
        *,
        raw_urn: str,
        tenant_guid,
        job_guid,
        filename: str,
        grn_number: str | None,
        po_number: str | None,
        mapping: dict[str, str | None],
        findings: dict[str, Any],
        counters: dict[str, int],
        match_summary: dict[str, Any] | None,
        approver_urn: str | None,
        approver_label: str,
    ) -> str:
        document_id = _document_id(job_guid)
        owners = [str(ACTOR_DATA_ENGINEER)]
        if approver_urn:
            owners.append(approver_urn)

        self.client.entities.upsert(
            Document.create_document(
                id=document_id,
                title=f"GRN import findings — {filename} ({job_guid})",
                text=_findings_markdown(
                    filename=filename,
                    tenant_guid=tenant_guid,
                    job_guid=job_guid,
                    grn_number=grn_number,
                    po_number=po_number,
                    mapping=mapping,
                    findings=findings,
                    counters=counters,
                    match_summary=match_summary,
                    approver_label=approver_label,
                ),
                subtype="Reference",
                related_assets=[raw_urn],
                owners=owners,
            )
        )
        return f"urn:li:document:{document_id}"
