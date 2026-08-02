"""The Code Generation extension of the Data Engineer Agent (agent_specifications.md §3).

Two things happen here, both entirely deterministic — no model is called:

* the confirmed mapping is serialised into a standalone, human-readable Python
  script that reproduces *this* import's renames, casts and validation rules;
* the transform itself is registered in DataHub as a **process** entity (a
  `DataJob` inside one static `DataFlow`), and the import's lineage is routed
  *through* it:

      raw_upload.<tenant>.<job>  →  transform-<tenant>-<job>  →  app_nwms_product
                                                              →  app_nwms_inventory

  which replaces the direct dataset-to-dataset edges Section 2 used to write.

The generation step needs no LLM because there is nothing left to infer: a human
confirmed the mapping at step 7, so turning it into code is transcription. That
is the whole point of the extension — the transform stops being an invisible
one-off inside the commit loop and becomes a reviewable artifact with a URN.

Column-level lineage survives the reroute via `fine_grained_lineages` on the
`DataJob`: dataset-level `inlets`/`outlets` alone would silently downgrade the
per-column edges Section 2 already emits.

Not tied to a database table, so it sits outside the `app_nwms_<table>_service.py`
naming convention, like `datahub_import_publisher.py`.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any, Optional

from datahub.metadata.schema_classes import (
    FineGrainedLineageClass,
    FineGrainedLineageDownstreamTypeClass,
    FineGrainedLineageUpstreamTypeClass,
)
from datahub.metadata.urns import SchemaFieldUrn
from datahub.sdk import DataFlow, DataJob

from app.agents.datahub_client import (
    ACTOR_DATA_ENGINEER,
    AGENT_FLOW_PLATFORM,
    DOMAIN_INVENTORY,
    ENV,
    IMPORT_FLOW_NAME,
    OWNERSHIP_TYPE_AI_AGENT,
    build_client,
    dataset_urn,
    import_transform_job_name,
    raw_upload_dataset_urn,
)
from app.schemas.app_nwms_data_import_job_schema import REQUIRED_CANONICAL_FIELDS
from app.services.datahub_import_publisher import CANONICAL_TARGETS, CanonicalTarget
from app.services.storage_service import build_object_path

if TYPE_CHECKING:  # pragma: no cover - typing only
    from datahub.sdk.main_client import DataHubClient

logger = logging.getLogger(__name__)

SCRIPT_CONTENT_TYPE = "text/x-python"

# Canonical native type → the caster the generated script applies to it, and how
# to describe that cast in a comment. Derived from CANONICAL_TARGETS rather than
# from a second copy of the field list, so a new canonical field only has to be
# declared once.
_CASTERS: dict[str, tuple[str, str]] = {
    "VARCHAR(255)": ("_text", "trimmed text"),
    "TEXT": ("_text", "trimmed text"),
    "NUMERIC(12,2)": ("_decimal", "non-negative decimal, 2dp"),
    "BIGINT": ("_integer", "non-negative integer"),
    # A bin code arrives as text and is resolved to the location's guid at
    # commit time — the cast is the lookup, not a parse.
    "UUID": ("_text", "bin code, resolved to a location guid by lookup"),
}

_NUMERIC_TYPES = ("NUMERIC(12,2)", "BIGINT")

# Canonical tables in the order the commit loop writes them — products before the
# inventory that references them. Everything generated here follows it, so the
# script reads in the order the import actually happened rather than alphabetically.
_TABLE_ORDER: list[str] = list(
    dict.fromkeys(target.table for target in CANONICAL_TARGETS.values())
)


@dataclass
class CodegenResult:
    """What the code-generation step managed to produce, recorded on the job.

    Reported separately from `PublishResult` because it can fail on its own:
    storage and GMS are different systems, and "the script is stored but the
    process entity is not" is a materially different thing to fix from either
    one alone.
    """

    status: str
    script_path: Optional[str] = None
    process_urn: Optional[str] = None
    flow_urn: Optional[str] = None
    lineage_edges: int = 0
    lineage_targets: list[str] = field(default_factory=list)
    error: Optional[str] = None

    def as_findings(self) -> dict[str, Any]:
        summary: dict[str, Any] = {
            "status": self.status,
            "script_path": self.script_path,
            "process_urn": self.process_urn,
            "flow_urn": self.flow_urn,
            "lineage_edges": self.lineage_edges,
            "lineage_targets": self.lineage_targets,
        }
        if self.error:
            summary["error"] = self.error
        return summary


# ---------------------------------------------------------------------------
# Shared derivation: which canonical column each mapped raw column feeds
# ---------------------------------------------------------------------------


def mapped_targets(
    mapping: dict[str, str | None]
) -> list[tuple[str, str, CanonicalTarget]]:
    """`(raw_column, canonical_field, target)` for every column that maps somewhere.

    Ordered by where the data lands rather than by spreadsheet order, so the
    generated script, the lineage edges and the process entity's properties all
    enumerate the mapping in the same, stable order.
    """
    resolved: list[tuple[str, str, CanonicalTarget]] = []
    for raw_column, canonical_field in mapping.items():
        target = CANONICAL_TARGETS.get(canonical_field or "")
        if target is None:
            continue
        resolved.append((raw_column, canonical_field or "", target))
    return sorted(
        resolved, key=lambda item: (_TABLE_ORDER.index(item[2].table), item[2].field)
    )


def confirmed_confidence_scores(mapping: dict[str, str | None]) -> dict[str, float]:
    """Per-field confidence for the process entity's properties.

    Every field here is 1.0, and that is a statement rather than a placeholder:
    what the process entity records is the confidence of the mapping it actually
    ran, and that mapping was confirmed by a human at the wizard's mapping step.
    The proposing agent's own per-column scores would be the more interesting
    number, but nothing persists them — `propose_mapping` writes nothing, and
    `/validate` accepts only the corrected mapping. `confidence_basis` on the
    entity says so, so a reader is never left guessing which of the two this is.
    """
    return {
        canonical_field: 1.0
        for _raw_column, canonical_field, _target in mapped_targets(mapping)
    }


def script_object_path(
    tenant_guid: uuid.UUID | str,
    job_guid: uuid.UUID | str,
    generated_on: date | None = None,
) -> str:
    """`{tenant}/{job}/generated_script_{YYYYMMDD}.py`.

    Deliberately the same tenant/job prefix the raw upload itself is stored
    under, so an import's artifacts sit together in one storage folder — hence
    reusing `build_object_path` rather than composing a second path convention.
    """
    stamp = (generated_on or datetime.now(timezone.utc).date()).strftime("%Y%m%d")
    return build_object_path(tenant_guid, job_guid, f"generated_script_{stamp}.py")


# ---------------------------------------------------------------------------
# Step 1: generate the script
# ---------------------------------------------------------------------------


def render_transform_script(
    *,
    tenant_guid: uuid.UUID | str,
    job_guid: uuid.UUID | str,
    filename: str,
    mapping: dict[str, str | None],
    findings: dict[str, Any] | None = None,
    counters: dict[str, Any] | None = None,
    approver_label: str = "the confirming user",
    generated_on: date | None = None,
) -> str:
    """Serialise one confirmed mapping into a runnable transform script.

    Everything variable — the renames, the per-field casts, the validation
    checks, the per-table projections — is generated from `mapping`; the helper
    functions around them are fixed. That split is on purpose: the generated
    parts are what a reviewer needs to read to know what this import did, and
    burying them inside a generic engine would defeat the artifact.
    """
    findings = findings or {}
    counters = counters or {}
    resolved = mapped_targets(mapping)
    ignored = sorted(column for column, target in mapping.items() if not target)
    generated_on = generated_on or datetime.now(timezone.utc).date()
    stamp = generated_on.isoformat()
    # The name the script is stored under, so its own usage line is copy-pasteable.
    basename = script_object_path(tenant_guid, job_guid, generated_on).rsplit("/", 1)[-1]

    by_table: dict[str, list[tuple[str, str, CanonicalTarget]]] = {}
    for raw_column, canonical_field, target in resolved:
        by_table.setdefault(target.table, []).append((raw_column, canonical_field, target))

    mapped_fields = [canonical_field for _, canonical_field, _ in resolved]

    lines: list[str] = [
        "#!/usr/bin/env python3",
        '"""Transform for Ant WMS import job {job} — generated, do not hand-edit.'.format(
            job=job_guid
        ),
        "",
        "Produced by the Data Engineer Agent's code-generation step",
        f"(agent_specifications.md §3) on {stamp}, from the column mapping",
        f"{approver_label} confirmed for `{filename}` before it was committed.",
        "",
        "Deterministic: no model wrote this file and none is needed to re-run it.",
        "Feeding the same source file back through it reproduces exactly the rows the",
        "import committed, which is the point — the transform is reviewable rather than",
        "an invisible one-off inside the commit loop.",
        "",
        f"Tenant     : {tenant_guid}",
        f"Import job : {job_guid}",
        f"Source file: {filename}",
        f"Raw upload : {raw_upload_dataset_urn(tenant_guid, job_guid)}",
        "",
        "When the import actually ran:",
        f"  rows read     : {findings.get('total_rows', 0)}",
        f"  rows valid    : {findings.get('valid_rows', 0)}",
        f"  rows rejected : {findings.get('invalid_rows', 0)}",
        f"  rows warned   : {findings.get('warning_rows', 0)}",
        f"  rows imported : {counters.get('imported', 0)}",
        "",
        "Usage:",
        f"    python {basename} source.csv [--locations location_guids.json]",
        "",
        "`--locations` is a JSON object of {bin code: location guid}; the import reads",
        "the equivalent from app_nwms_wh_layout_node_location. Without it every row is",
        "treated as having an unknown bin, exactly as an unlocated import does.",
        '"""',
        "",
        "from __future__ import annotations",
        "",
        "import argparse",
        "import csv",
        "import json",
        "import sys",
        "from decimal import Decimal, InvalidOperation",
        "",
        "# ---------------------------------------------------------------------------",
        "# The confirmed mapping",
        "# ---------------------------------------------------------------------------",
        "",
        "# Raw spreadsheet column -> canonical field.",
        "COLUMN_MAPPING = {",
    ]
    for raw_column, canonical_field, _ in resolved:
        lines.append(f"    {raw_column!r}: {canonical_field!r},")
    lines += [
        "}",
        "",
        f"# Columns present in {filename!r} that the reviewer deliberately left unmapped.",
        f"IGNORED_COLUMNS = {ignored!r}",
        "",
        "# Canonical field -> (table, column, native type) it lands in.",
        "TARGETS = {",
    ]
    for _, canonical_field, target in resolved:
        lines.append(
            f"    {canonical_field!r}: ({target.table!r}, {target.field!r}, {target.native_type!r}),"
        )
    lines += [
        "}",
        "",
        "",
        "# ---------------------------------------------------------------------------",
        "# Casts",
        "# ---------------------------------------------------------------------------",
        "",
        "",
        "def _text(value):",
        '    """Trimmed text; an empty cell becomes an empty string, never None."""',
        '    return (value or "").strip()',
        "",
        "",
        "def _decimal(value):",
        '    """A non-negative decimal, or None if the cell cannot be one."""',
        "    try:",
        '        parsed = Decimal(_text(value).replace(",", ""))',
        "    except (InvalidOperation, ValueError, AttributeError):",
        "        return None",
        "    if not parsed.is_finite() or parsed < 0:",
        "        return None",
        "    return parsed",
        "",
        "",
        "def _integer(value):",
        '    """A non-negative whole number, or None. 3.5 is not an integer; 3.0 is."""',
        "    parsed = _decimal(value)",
        "    if parsed is None or parsed != parsed.to_integral_value():",
        "        return None",
        "    return int(parsed)",
        "",
        "",
        "def rename(raw_row):",
        '    """Applies COLUMN_MAPPING. Columns outside it are dropped, not carried."""',
        "    return {",
        "        field: _text(raw_row.get(column))",
        "        for column, field in COLUMN_MAPPING.items()",
        "    }",
        "",
        "",
        "def cast(values):",
        '    """One line per mapped canonical field, typed to the column it lands in."""',
        "    return {",
    ]
    for _, canonical_field, target in resolved:
        caster, note = _CASTERS.get(target.native_type, ("_text", "trimmed text"))
        lines.append(
            f"        {canonical_field!r}: {caster}(values.get({canonical_field!r})),"
            f"  # -> {target.table}.{target.field} {target.native_type} — {note}"
        )
    lines += [
        "    }",
        "",
        "",
        "# ---------------------------------------------------------------------------",
        "# Validation — the checks that actually ran on this import",
        "# ---------------------------------------------------------------------------",
        "",
        "",
        "def validate(values, seen_skus, location_guids):",
        '    """Returns (errors, warnings). Errors reject the row; warnings do not."""',
        "    errors = []",
        "    warnings = []",
        "",
        "    # Non-null checks.",
    ]
    for required_field in REQUIRED_CANONICAL_FIELDS:
        if required_field in mapped_fields:
            lines.append(
                f"    if not values.get({required_field!r}):"
            )
            lines.append(f"        errors.append('missing {required_field}')")
    if "sku" in mapped_fields:
        lines += [
            "",
            "    # sku uniqueness, within this file. A sku that merely already exists for",
            "    # the tenant is a warning — the import upserts it rather than skipping it.",
            "    sku = values.get('sku')",
            "    if sku and sku in seen_skus:",
            "        errors.append(f\"duplicate sku '{sku}' within file\")",
        ]

    numeric_fields = [
        (canonical_field, target)
        for _, canonical_field, target in resolved
        if target.native_type in _NUMERIC_TYPES
    ]
    if numeric_fields:
        lines += ["", "    # Type checks on the numeric columns."]
        for canonical_field, target in numeric_fields:
            caster, _note = _CASTERS[target.native_type]
            expected = (
                "a non-negative number"
                if target.native_type == "NUMERIC(12,2)"
                else "a non-negative integer"
            )
            lines += [
                f"    raw_{canonical_field} = values.get({canonical_field!r})",
                f"    if raw_{canonical_field} and {caster}(raw_{canonical_field}) is None:",
                f"        errors.append(f\"{canonical_field} '{{raw_{canonical_field}}}' is not {expected}\")",
            ]

    if "location_code" in mapped_fields:
        lines += [
            "",
            "    # Referential check: a supplied bin code must resolve for this tenant.",
            "    # An unknown code is a warning, not an error — rejecting an otherwise-good",
            "    # row over a typo'd bin would lose real stock data, so the stock is",
            "    # imported unlocated and queued for putaway instead.",
            "    location_code = values.get('location_code')",
            "    if location_code and location_code not in location_guids:",
            "        warnings.append(",
            "            f\"location_code '{location_code}' does not exist in this warehouse — \"",
            '            "the stock will be imported unlocated and queued for putaway"',
            "        )",
        ]

    lines += [
        "",
        "    return errors, warnings",
        "",
        "",
        "# ---------------------------------------------------------------------------",
        "# Transform",
        "# ---------------------------------------------------------------------------",
        "",
        "",
        "def transform(rows, location_guids=None):",
        '    """Renames, casts, validates, and projects onto the canonical tables."""',
        "    location_guids = location_guids or {}",
        "    seen_skus = set()",
        "    result = {",
    ]
    for table in by_table:  # insertion order == _TABLE_ORDER
        lines.append(f"        {table!r}: [],")
    lines += [
        '        "rejected": [],',
        '        "warnings": [],',
        "    }",
        "",
        "    for row_number, raw_row in enumerate(rows, start=2):  # header is row 1",
        "        values = rename(raw_row)",
        "        errors, warnings = validate(values, seen_skus, location_guids)",
    ]
    if "sku" in mapped_fields:
        lines += [
            "        if values.get('sku'):",
            "            seen_skus.add(values['sku'])",
        ]
    lines += [
        "",
        "        for warning in warnings:",
        '            result["warnings"].append({"row": row_number, "issue": warning})',
        "        if errors:",
        '            result["rejected"].append({"row": row_number, "errors": errors})',
        "            continue",
        "",
        "        typed = cast(values)",
    ]

    for table in by_table:  # insertion order == _TABLE_ORDER
        columns = by_table[table]
        if table == "app_nwms_inventory":
            # Inventory rows only exist for stock that was actually supplied, which
            # is what the commit loop does too — a zero quantity creates no row.
            quantity_mapped = any(
                canonical_field == "quantity_on_hand" for _, canonical_field, _ in columns
            )
            if quantity_mapped:
                lines += [
                    "",
                    "        # Inventory only gets a row when the file supplied stock.",
                    "        if typed.get('quantity_on_hand'):",
                ]
                indent = "            "
            else:
                lines += ["", "        # Inventory row, one per accepted line."]
                indent = "        "
        else:
            lines += ["", f"        # {table} row, one per accepted line."]
            indent = "        "

        lines.append(f"{indent}result[{table!r}].append({{")
        for _, canonical_field, target in columns:
            if canonical_field == "location_code":
                lines.append(
                    f"{indent}    {target.field!r}: location_guids.get(typed['location_code']),"
                    "  # unresolved -> unlocated + putaway"
                )
            else:
                lines.append(f"{indent}    {target.field!r}: typed[{canonical_field!r}],")
        lines.append(f"{indent}}})")

    lines += [
        "",
        "    return result",
        "",
        "",
        "def main(argv=None):",
        "    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])",
        '    parser.add_argument("source", help="the .csv export of the uploaded file")',
        "    parser.add_argument(",
        '        "--locations",',
        '        help="JSON file of {bin code: location guid}; omitted means none are known",',
        "    )",
        "    args = parser.parse_args(argv)",
        "",
        "    location_guids = {}",
        "    if args.locations:",
        '        with open(args.locations, encoding="utf-8") as handle:',
        "            location_guids = json.load(handle)",
        "",
        '    with open(args.source, newline="", encoding="utf-8-sig") as handle:',
        "        result = transform(csv.DictReader(handle), location_guids)",
        "",
        "    json.dump(result, sys.stdout, indent=2, default=str)",
        '    sys.stdout.write("\\n")',
        '    return 1 if result["rejected"] else 0',
        "",
        "",
        'if __name__ == "__main__":',
        "    raise SystemExit(main())",
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Steps 3 and 4: the process entity, and the lineage routed through it
# ---------------------------------------------------------------------------


class DataHubCodegenPublisher:
    """Registers one import's transform as a process entity and reroutes its lineage.

    Same lazy-client shape as `DataHubImportPublisher` — importing this module
    opens no connection, and tests inject a fake client and assert on the
    entities it received.
    """

    def __init__(self, client: "DataHubClient | None" = None) -> None:
        self._client = client

    @property
    def client(self) -> "DataHubClient":
        if self._client is None:
            self._client = build_client()
        return self._client

    def publish_process(
        self,
        *,
        tenant_guid: uuid.UUID | str,
        job_guid: uuid.UUID | str,
        filename: str,
        mapping: dict[str, str | None],
        script_path: str,
        confidence_scores: dict[str, float],
        findings: dict[str, Any] | None = None,
        counters: dict[str, Any] | None = None,
        approver_label: str = "the confirming user",
    ) -> CodegenResult:
        """Upsert the flow, the job, and the lineage that runs through it.

        Synchronous — the DataHub SDK is `requests`-based, so the caller runs
        this off the event loop.
        """
        findings = findings or {}
        counters = counters or {}
        resolved = mapped_targets(mapping)
        raw_urn = raw_upload_dataset_urn(tenant_guid, job_guid)

        flow = self._upsert_flow()

        # dict.fromkeys, not sorted(): keeps the canonical product-then-inventory
        # order that mapped_targets already established.
        outlets = list(dict.fromkeys(target.table for _, _, target in resolved))
        fine_grained = [
            FineGrainedLineageClass(
                upstreamType=FineGrainedLineageUpstreamTypeClass.FIELD_SET,
                downstreamType=FineGrainedLineageDownstreamTypeClass.FIELD_SET,
                upstreams=[str(SchemaFieldUrn(raw_urn, raw_column))],
                downstreams=[
                    str(SchemaFieldUrn(dataset_urn(target.table), target.field))
                ],
                transformOperation=(
                    f"rename to {canonical_field}, cast to {target.native_type}"
                ),
            )
            for raw_column, canonical_field, target in resolved
        ]

        job = DataJob(
            name=import_transform_job_name(tenant_guid, job_guid),
            flow=flow,
            display_name=f"Transform — {filename}",
            description=self._job_description(
                filename=filename,
                job_guid=job_guid,
                script_path=script_path,
                resolved=resolved,
                counters=counters,
                approver_label=approver_label,
            ),
            subtype="Transformation",
            domain=DOMAIN_INVENTORY,
            owners=[(ACTOR_DATA_ENGINEER, OWNERSHIP_TYPE_AI_AGENT)],
            inlets=[raw_urn],
            outlets=[dataset_urn(table) for table in outlets],
            fine_grained_lineages=fine_grained,
            custom_properties={
                "generated_by": str(ACTOR_DATA_ENGINEER),
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "tenant_guid": str(tenant_guid),
                "import_job_guid": str(job_guid),
                "source_filename": filename,
                "script_path": script_path,
                "confidence_scores": json.dumps(confidence_scores, sort_keys=True),
                # Reading a bare confidence of 1.0 without this is misleading: it
                # is the *post-confirmation* confidence, not the agent's own
                # per-column score, which is never persisted (the proposal step
                # writes nothing — see DataImportJobService.propose_mapping).
                "confidence_basis": (
                    "human-confirmed at the mapping step; the proposing agent's "
                    "per-column scores are not persisted"
                ),
                "mapping_json": json.dumps(
                    {
                        raw_column: canonical_field
                        for raw_column, canonical_field, _ in resolved
                    },
                    sort_keys=True,
                ),
                "confirmed_by": approver_label,
                "rows_imported": str(counters.get("imported", 0)),
                "rows_rejected": str(counters.get("skipped", 0)),
            },
        )
        self.client.entities.upsert(job)

        logger.info(
            "Registered transform process %s (%d column edges into %s), script at %s",
            job.urn,
            len(fine_grained),
            ", ".join(outlets) or "nothing",
            script_path,
        )
        return CodegenResult(
            status="ok",
            script_path=script_path,
            process_urn=str(job.urn),
            flow_urn=str(flow.urn),
            lineage_edges=len(fine_grained),
            lineage_targets=outlets,
        )

    # -- the flow every import transform belongs to -------------------------

    def _upsert_flow(self) -> DataFlow:
        """One flow for every import, ever — same URN, static properties.

        Upserting it per job is cheap and idempotent, and it means the flow
        exists even on a fresh DataHub that never ran the bootstrap script.
        """
        flow = DataFlow(
            platform=AGENT_FLOW_PLATFORM,
            name=IMPORT_FLOW_NAME,
            env=ENV,
            display_name="Ant WMS inventory import",
            description=(
                "The Data Engineer Agent's inventory import pipeline. Each committed "
                "import is one job inside this flow, carrying the generated transform "
                "script for that file's confirmed column mapping and sitting in the "
                "lineage graph between the raw upload and the canonical tables."
            ),
            subtype="Pipeline",
            domain=DOMAIN_INVENTORY,
            owners=[(ACTOR_DATA_ENGINEER, OWNERSHIP_TYPE_AI_AGENT)],
        )
        self.client.entities.upsert(flow)
        return flow

    @staticmethod
    def _job_description(
        *,
        filename: str,
        job_guid: uuid.UUID | str,
        script_path: str,
        resolved: list[tuple[str, str, CanonicalTarget]],
        counters: dict[str, Any],
        approver_label: str,
    ) -> str:
        rename_lines = "\n".join(
            f"- `{raw_column}` → `{target.table}.{target.field}` "
            f"({target.native_type})"
            for raw_column, _canonical_field, target in resolved
        )
        return (
            f"Generated transform for import job `{job_guid}` (`{filename}`).\n\n"
            f"Confirmed by {approver_label}, then serialised to a standalone Python "
            f"script stored at `{script_path}`. Re-running that script on the same "
            "file reproduces the rows this import committed.\n\n"
            "Column renames and casts:\n\n"
            f"{rename_lines or '- (nothing was mapped)'}\n\n"
            f"Rows imported: {counters.get('imported', 0)}; "
            f"rows rejected: {counters.get('skipped', 0)}."
        )
