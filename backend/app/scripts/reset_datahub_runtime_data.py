"""Wipe every entity the four agents write at runtime, via `datahub delete`.

Restores the local DataHub instance to the state it was in immediately after
`bootstrap_datahub.py`'s first run — without stopping any container, without
`datahub docker quickstart`, and without re-running bootstrap. No PAT
regeneration needed either, since GMS never restarts.

Run it from the backend directory with the venv active::

    python -m app.scripts.reset_datahub_runtime_data              # asks to confirm
    python -m app.scripts.reset_datahub_runtime_data --dry-run    # preview only
    python -m app.scripts.reset_datahub_runtime_data --force      # no prompt

What this deletes — everything an agent creates while the app runs:
    - every dataset on platform "file"                     (raw uploads)
    - every dataset on platform "ant-wms-sku"               (per-SKU entities,
      which is also where every demand/reslot tag actually lives)
    - every dataset on platform "ant-wms-procurement-line"  (PO/GRN line entities)
    - every dataJob inside the "ant-wms-data-import" or
      "ant-wms-warehouse-optimization" flows, then the two flows themselves
    - every document whose id matches one of the known dynamic-rationale/
      findings prefixes (see DYNAMIC_DOCUMENT_PREFIXES below)
    - every order-freshness assertion (one per tenant, created lazily by the
      Market Trend Analyst's trust gate — plus the legacy pre-tenant global one
      that bootstrap used to create, if this instance is old enough to have it)

What this deliberately leaves alone — bootstrap_datahub.py's own output:
    - the 4 domains, the glossary node + 9 terms, the 7 tags, the 6 actors +
      the AI Agent ownership type, the 12 table-level datasets on platform
      "postgres", the data product, and the 2 Institutional Knowledge documents.

Why entity-type-only filters aren't safe here, verified live against this
instance before writing this script:
    - `--entity-type document` with no other filter returns the 2 bootstrap
      documents right alongside the dynamic ones — a blanket delete would
      destroy part of the scaffold.
    - `--entity-type dataJob` with no other filter returned, alongside our own
      transform job, `document_chunking` — a DataHub-internal system job
      unrelated to Ant WMS entirely. A blanket delete there would have taken
      out DataHub's own infrastructure.
That's why both categories are enumerated with the SDK and filtered in Python
before being handed to `datahub delete by-filter --urn-file`, rather than
trusting a single CLI-side filter.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from app.agents.datahub_client import (
    ENV,
    PROCUREMENT_LINE_PLATFORM,
    RAW_UPLOAD_PLATFORM,
    SKU_PLATFORM,
    build_client,
    decision_flow_urn,
    import_flow_urn,
)
from app.services.datahub_trend_publisher import FRESHNESS_ASSERTION_URN_PREFIX

# Document-id prefixes every runtime publisher uses. Not exported from
# datahub_client.py like the platform/flow constants are, because each one is
# only ever built and read inside its own publisher file — see
# datahub_import_publisher.py, datahub_grn_import_publisher.py,
# datahub_putaway_publisher.py, datahub_trend_publisher.py (two of its own),
# datahub_optimization_publisher.py. If a publisher ever changes its scheme,
# this list has to change with it by hand — there's no single source of truth
# to import instead.
DYNAMIC_DOCUMENT_PREFIXES = [
    "ant-wms-import-findings-",
    "ant-wms-grn-import-findings-",
    "ant-wms-putaway-rationale-",
    "ant-wms-trend-rationale-",
    "ant-wms-trend-decline-",
    "ant-wms-optimization-rationale-",
]

# (report label, platform) — every one of these is deleted by a direct
# `datahub delete by-filter --platform ...` call. Safe as a blanket filter,
# unlike document/dataJob above, because nothing else in this DataHub instance
# is ever registered on these three platforms.
PLATFORM_CATEGORIES = [
    ("raw uploads", RAW_UPLOAD_PLATFORM),
    ("per-SKU entities (tags live here)", SKU_PLATFORM),
    ("PO/GRN line entities", PROCUREMENT_LINE_PLATFORM),
]


def _run_datahub_delete(*args: str) -> None:
    subprocess.run(["datahub", "delete", "by-filter", *args], check=True)


def _delete_by_platform(label: str, platform: str, dry_run: bool) -> None:
    print(f"\n=== {label} (platform={platform})")
    args = ["--entity-type", "dataset", "--platform", platform, "--env", ENV, "--hard", "-f"]
    if dry_run:
        args.append("-n")
    _run_datahub_delete(*args)


def _delete_by_urn_file(label: str, urns: list[str], dry_run: bool) -> None:
    print(f"\n=== {label} ({len(urns)} found)")
    if not urns:
        print("  nothing to delete")
        return
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        f.write("\n".join(urns))
        path = f.name
    try:
        args = ["--urn-file", path, "--hard", "-f"]
        if dry_run:
            args.append("-n")
        _run_datahub_delete(*args)
    finally:
        Path(path).unlink(missing_ok=True)


def _delete_by_urn(label: str, urn: str, dry_run: bool) -> None:
    print(f"\n=== {label}")
    args = ["--urn", urn, "--hard", "-f"]
    if dry_run:
        args.append("-n")
    _run_datahub_delete(*args)


def _find_import_job_urns(graph) -> list[str]:
    """Every dataJob inside either agent flow — the substring check is exact,
    not fuzzy: a DataJobUrn's string form embeds its parent DataFlowUrn's
    string form verbatim inside parentheses, so this can't false-positive on
    an unrelated job the way a text search could.
    """
    flow_fragments = [str(import_flow_urn()), str(decision_flow_urn())]
    all_jobs = graph.get_urns_by_filter(entity_types=["dataJob"])
    return [urn for urn in all_jobs if any(fragment in urn for fragment in flow_fragments)]


def _find_dynamic_document_urns(graph) -> list[str]:
    """Every document whose id starts with a known runtime-publisher prefix.

    Deliberately excludes the 2 bootstrap documents (`ant-wms-app-nwms-
    product-agents`, `ant-wms-app-nwms-inventory-agents`) since neither
    matches any prefix in DYNAMIC_DOCUMENT_PREFIXES.
    """
    all_docs = graph.get_urns_by_filter(entity_types=["document"])
    matched = []
    for urn in all_docs:
        doc_id = urn.split("urn:li:document:", 1)[-1]
        if any(doc_id.startswith(prefix) for prefix in DYNAMIC_DOCUMENT_PREFIXES):
            matched.append(urn)
    return matched


def _find_freshness_assertion_urns(graph) -> list[str]:
    """Every order-freshness assertion this app has written.

    Per-tenant now, so these accumulate one per tenant that has ever run a Market
    Trend Analyst cycle — runtime data, not scaffold. The prefix also catches the
    legacy global `ant-wms-order-freshness` assertion that bootstrap's removed
    Phase 2H used to create, which is otherwise dead weight holding a stale
    FAILURE nothing ever rewrites.
    """
    all_assertions = graph.get_urns_by_filter(entity_types=["assertion"])
    return [
        urn for urn in all_assertions if urn.startswith(FRESHNESS_ASSERTION_URN_PREFIX)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run", action="store_true", help="Print what would be deleted; delete nothing."
    )
    parser.add_argument("--force", action="store_true", help="Skip the confirmation prompt.")
    args = parser.parse_args()

    # Unbuffered even when stdout isn't a tty (redirected to a log file, say) —
    # otherwise these prints bunch up after the delete subprocesses' own output
    # instead of interleaving with it, since the two buffer independently.
    sys.stdout.reconfigure(line_buffering=True)

    client = build_client()
    client.test_connection()
    graph = client._graph

    print("Ant WMS — reset DataHub runtime data")
    print("Restores the instance to its state right after bootstrap_datahub.py's first run.")
    print(
        "Leaves the bootstrap scaffold (domains, glossary, tags, the 12 table datasets,\n"
        "data product, and the 2 Institutional Knowledge documents) untouched.\n"
    )

    job_urns = _find_import_job_urns(graph)
    doc_urns = _find_dynamic_document_urns(graph)
    assertion_urns = _find_freshness_assertion_urns(graph)
    flow_urns = [
        ("import flow", str(import_flow_urn())),
        ("optimization decision flow", str(decision_flow_urn())),
    ]

    print("Will delete:")
    for label, platform in PLATFORM_CATEGORIES:
        print(f"  - every dataset on platform '{platform}' ({label})")
    print(f"  - {len(job_urns)} dataJob(s) inside the import/optimization flows")
    print(f"  - {len(doc_urns)} dynamic rationale/findings document(s)")
    print(f"  - {len(assertion_urns)} order-freshness assertion(s)")
    print("  - the 2 agent-process flows themselves")

    if not args.dry_run and not args.force:
        answer = input("\nProceed? [y/N] ").strip().lower()
        if answer != "y":
            print("Aborted.")
            return

    # Children before parents: dataJobs before the flows that contain them.
    for label, platform in PLATFORM_CATEGORIES:
        _delete_by_platform(label, platform, args.dry_run)

    _delete_by_urn_file("Import/optimization dataJobs", job_urns, args.dry_run)
    _delete_by_urn_file("Dynamic rationale/findings documents", doc_urns, args.dry_run)
    _delete_by_urn_file("Order-freshness assertions", assertion_urns, args.dry_run)

    for label, urn in flow_urns:
        _delete_by_urn(label, urn, args.dry_run)

    print("\nDry run complete — nothing was deleted." if args.dry_run else "\nDone.")


if __name__ == "__main__":
    main()
