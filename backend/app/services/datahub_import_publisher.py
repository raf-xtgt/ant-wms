"""Deterministic DataHub writes for a committed inventory import.

This is the *writing* half of the Data Engineer Agent (agent_specifications.md §2
step 8). It is deliberately not agent code: an LLM proposed the mapping and a
human confirmed it, and what happens from here is mechanical. Every URN it emits
is derived from (tenant, job), so re-committing the same job updates the same
entities rather than growing the catalog.

What it writes, all after the Postgres commit has already succeeded:

* the raw upload as a first-class dataset entity, `raw_upload.<tenant>.<job>`,
  with the file's real columns as its schema fields;
* **column-level** lineage, one edge per confirmed mapping, from that entity to
  `app_nwms_product` / `app_nwms_inventory`;
* a findings document on the raw upload recording the mapping and the quality
  findings — this is what a later import reads back to reuse a confirmed mapping;
* ownership: the Data Engineer Agent as technical owner, the confirming human as
  approver.

Not tied to a database table, so it sits outside the `app_nwms_<table>_service.py`
naming convention, like `storage_service.py`.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Optional

from datahub.emitter.mcp import MetadataChangeProposalWrapper
from datahub.metadata import schema_classes as models
from datahub.sdk.dataset import Dataset
from datahub.sdk.document import Document

from app.agents.datahub_client import (
    ACTOR_DATA_ENGINEER,
    DOMAIN_INVENTORY,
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


@dataclass(frozen=True)
class CanonicalTarget:
    """Where one canonical field actually lands, for the lineage edge."""

    table: str
    field: str
    native_type: str


# The mapping wizard's canonical fields, resolved to the real dataset + column the
# committed rows land in. This is what turns a confirmed mapping into column-level
# lineage rather than a single dataset-to-dataset arrow.
CANONICAL_TARGETS: dict[str, CanonicalTarget] = {
    "sku": CanonicalTarget("app_nwms_product", "sku", "VARCHAR(255)"),
    "name": CanonicalTarget("app_nwms_product", "name", "VARCHAR(255)"),
    "description": CanonicalTarget("app_nwms_product", "description", "TEXT"),
    "category": CanonicalTarget("app_nwms_product", "category", "VARCHAR(255)"),
    "unit_cost": CanonicalTarget("app_nwms_product", "unit_cost", "NUMERIC(12,2)"),
    "reorder_point": CanonicalTarget("app_nwms_product", "reorder_point", "BIGINT"),
    "quantity_on_hand": CanonicalTarget("app_nwms_inventory", "quantity_on_hand", "BIGINT"),
    # A supplied bin code is resolved to a location guid during commit, so the
    # column it truly feeds is the FK, not the human-readable code.
    "location_code": CanonicalTarget(
        "app_nwms_inventory", "layout_node_location_guid", "UUID"
    ),
}


@dataclass
class PublishResult:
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
    return f"ant-wms-import-findings-{job_guid}"


def _findings_markdown(
    *,
    filename: str,
    tenant_guid: uuid.UUID | str,
    job_guid: uuid.UUID | str,
    mapping: dict[str, str | None],
    findings: dict[str, Any],
    counters: dict[str, int],
    approver_label: str,
) -> str:
    """The narrative a later import reads back to reuse this mapping.

    Written for two audiences at once: a human browsing the catalog, and the next
    run of the Data Engineer Agent, which finds this document through
    `get_entities` on the raw upload and treats a confirmed mapping here as
    outranking its own fresh guess. That is why the mapping table is spelled out
    column by column rather than summarised.
    """
    mapped = {column: target for column, target in mapping.items() if target}
    ignored = [column for column, target in mapping.items() if not target]

    lines = [
        f"# Import findings — {filename}",
        "",
        "Produced by the **Data Engineer Agent** and confirmed by "
        f"{approver_label} before commit.",
        "",
        f"- Tenant: `{tenant_guid}`",
        f"- Import job: `{job_guid}`",
        f"- Source file: `{filename}`",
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
        f"- Rows imported: **{counters.get('imported', 0)}**",
        f"- Rows skipped: **{counters.get('skipped', 0)}**",
        f"- Products created: **{counters.get('products_created', 0)}**",
        f"- Products updated: **{counters.get('products_updated', 0)}**",
        f"- Putaway tasks created: **{counters.get('putaway_tasks_created', 0)}**",
        "",
        "Column-level lineage from this upload to the canonical tables is recorded "
        "on this entity, one edge per mapped column.",
        "",
    ]
    return "\n".join(lines)


class DataHubImportPublisher:
    """Writes one committed import into DataHub.

    The client is built lazily so that importing this module — and therefore the
    import-job service — never opens a connection. Tests inject a fake client and
    assert on the calls it received.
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
        approver_urn: str | None = None,
        approver_label: str | None = None,
    ) -> PublishResult:
        """Register the upload, its lineage and its findings. Synchronous — the
        DataHub SDK is `requests`-based, so the caller runs this off the event
        loop."""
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
            approver_urn=approver_urn,
            approver_label=label,
        )

        edges, targets = self._write_column_lineage(str(raw_urn), mapping)

        document_urn = self._attach_findings_document(
            raw_urn=str(raw_urn),
            tenant_guid=tenant_guid,
            job_guid=job_guid,
            filename=filename,
            mapping=mapping,
            findings=findings,
            counters=counters,
            approver_urn=approver_urn,
            approver_label=label,
        )

        logger.info(
            "Published import %s to DataHub: %s (%d column lineage edges into %s)",
            job_guid,
            raw_urn,
            edges,
            ", ".join(targets) or "nothing",
        )
        return PublishResult(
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

        dataset = Dataset(
            platform=RAW_UPLOAD_PLATFORM,
            name=raw_upload_dataset_name(tenant_guid, job_guid),
            env=ENV,
            display_name=filename,
            description=(
                f"Raw inventory upload `{filename}`, staged for import job "
                f"`{job_guid}`.\n\n"
                "Registered by the Data Engineer Agent. The confirmed column "
                "mapping for this file was:\n\n"
                + (
                    "\n".join(
                        f"- `{column}` → `{target}`"
                        for column, target in sorted(mapped.items(), key=lambda i: i[1] or "")
                    )
                    or "- (no columns were mapped)"
                )
                + "\n\nColumn-level lineage from here into the canonical tables is "
                "recorded on this entity."
            ),
            subtype="Upload",
            domain=DOMAIN_INVENTORY,
            owners=owners,
            schema=schema_fields,
            custom_properties={
                "tenant_guid": str(tenant_guid),
                "import_job_guid": str(job_guid),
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
                "rows_imported": str(counters.get("imported", 0)),
                "confirmed_by": approver_label,
                "produced_by_agent": str(ACTOR_DATA_ENGINEER),
            },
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

    # -- step 8: column-level lineage ---------------------------------------

    def _write_column_lineage(
        self, raw_urn: str, mapping: dict[str, str | None]
    ) -> tuple[int, list[str]]:
        """One `add_lineage` call per canonical target, carrying its column map.

        `column_lineage` takes `{downstream_column: [upstream_column, ...]}` — the
        direction reads backwards, which is exactly the mistake worth not making:
        the key is the canonical field, the value is the raw spreadsheet column.
        """
        by_table: dict[str, dict[str, list[str]]] = {}
        for raw_column, canonical_field in mapping.items():
            destination = CANONICAL_TARGETS.get(canonical_field or "")
            if destination is None:
                continue
            by_table.setdefault(destination.table, {})[destination.field] = [raw_column]

        edges = 0
        targets: list[str] = []
        for table, column_lineage in sorted(by_table.items()):
            self.client.lineage.add_lineage(
                upstream=raw_urn,
                downstream=str(dataset_urn(table)),
                column_lineage=column_lineage,
            )
            edges += len(column_lineage)
            targets.append(table)
        return edges, targets

    # -- step 8: findings document ------------------------------------------

    def _attach_findings_document(
        self,
        *,
        raw_urn: str,
        tenant_guid,
        job_guid,
        filename: str,
        mapping: dict[str, str | None],
        findings: dict[str, Any],
        counters: dict[str, int],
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
                title=f"Import findings — {filename} ({job_guid})",
                text=_findings_markdown(
                    filename=filename,
                    tenant_guid=tenant_guid,
                    job_guid=job_guid,
                    mapping=mapping,
                    findings=findings,
                    counters=counters,
                    approver_label=approver_label,
                ),
                subtype="Reference",
                related_assets=[raw_urn],
                owners=owners,
            )
        )
        return f"urn:li:document:{document_id}"
