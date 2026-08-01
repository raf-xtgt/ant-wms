"""End-to-end check of the Data Engineer Agent's definition of done.

This is the test the automated suite deliberately does not contain: it uses the
real DataHub instance, the real Vertex AI model, the real Supabase database and
the real staged file. Run it from the backend directory with the venv active::

    python -m app.scripts.verify_data_engineer_agent

What it proves (agent_specifications.md §2, "Definition of done"): upload the same
data twice with deliberately different but semantically equivalent column
headers, and

  (a) both runs land on the same canonical fields,
  (b) the second run's proposal is *visibly* informed by the first — the tool
      trace printed below shows the search that found run 1's raw upload entity
      and the mapping it read back off it,
  (c) both runs leave real, inspectable lineage in the DataHub UI.

It drives the FastAPI app in-process (no uvicorn needed) so every request goes
through the same routers, services and dependencies a browser would hit.
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import os
import sys
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from app.agents.datahub_client import build_client, raw_upload_dataset_urn
from app.config import settings

# test-data/ sits at the project root, outside the ant-wms git repo:
# .../datahub-agent/test-data, while this file is .../datahub-agent/ant-wms/backend/app/scripts.
FIXTURE = Path(__file__).resolve().parents[4] / "test-data" / "dummy_inventory_sample.csv"

DATAHUB_UI = "http://localhost:9002"

# Run 2's headers: same data, same meaning, deliberately different names. This is
# the actual test — run 1's headers are already canonical, so it only proves the
# plumbing works.
RENAMED_HEADERS = {
    "sku": "SKU",
    "name": "Product Name",
    "description": "Desc",
    "category": "Cat",
    "unit_cost": "Unit Cost ($)",
    "reorder_point": "Reorder Pt",
    "quantity_on_hand": "Qty On Hnd",
}


def rule(text: str = "") -> None:
    print()
    print("=" * 78)
    if text:
        print(text)
        print("=" * 78)


def rename_columns(raw: bytes, renames: dict[str, str]) -> bytes:
    """Rewrite the fixture's header row, leaving every data row untouched."""
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")))
    rows = list(reader)
    rows[0] = [renames.get(header, header) for header in rows[0]]

    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    return buffer.getvalue().encode("utf-8")


async def run_import(
    client: AsyncClient,
    headers: dict[str, str],
    warehouse_guid: str,
    filename: str,
    content: bytes,
    label: str,
) -> dict:
    rule(f"{label}: upload → propose-mapping → validate → commit")

    upload = await client.post(
        "/api/nwms/data-import-jobs/upload",
        headers=headers,
        data={"warehouse_guid": warehouse_guid},
        files={"file": (filename, content, "text/csv")},
        timeout=120.0,
    )
    upload.raise_for_status()
    job_guid = upload.json()["job_guid"]
    print(f"\nuploaded {filename} as job {job_guid}")
    print(f"columns: {upload.json()['headers']}")

    print("\n--- calling the agent (gemini-2.5-flash + read-only DataHub tools) ...")
    proposed = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/propose-mapping",
        headers=headers,
        timeout=300.0,
    )
    if proposed.status_code != 200:
        print(f"PROPOSE FAILED {proposed.status_code}: {proposed.text}")
        proposed.raise_for_status()
    proposal = proposed.json()

    print("\n--- what the agent actually called (this is the (b) evidence)")
    for call in proposal["tool_calls"]:
        print(f"\n  {call['tool']}({call['args']})")
        print(f"    -> {call['result_preview'][:500]}")

    print("\n--- the agent's narrative")
    print(proposal["narrative"] or "(none)")

    print("\n--- proposed mapping")
    for item in proposal["mappings"]:
        print(
            f"  {item['raw_column']!r:<20} -> {item['canonical_field']:<18} "
            f"conf {item['confidence']:.2f}   {item['rationale']}"
        )
    for item in proposal["unmatched_columns"]:
        print(f"  {item['raw_column']!r:<20} -> (unmatched)      {item['reason']}")

    print(f"\n  prior_mapping_note:      {proposal['prior_mapping_note']}")
    print(f"  prior_raw_upload_urns:   {proposal['prior_raw_upload_urns']}")
    print(f"  overall_confidence:      {proposal['overall_confidence']}")

    # The human confirmation checkpoint. Here the "human" accepts the proposal
    # verbatim — in the wizard this is where corrections would be made.
    validated = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/validate",
        headers=headers,
        json={"mapping": proposal["mapping"]},
        timeout=120.0,
    )
    validated.raise_for_status()
    findings = validated.json()
    print(
        f"\nvalidate: {findings['total_rows']} rows, {findings['valid_rows']} valid, "
        f"{findings['invalid_rows']} invalid, {findings['warning_rows']} with warnings"
    )

    committed = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/commit",
        headers=headers,
        timeout=300.0,
    )
    committed.raise_for_status()
    result = committed.json()
    print(
        f"commit:   {result['imported']} imported, {result['products_created']} products "
        f"created, {result['putaway_tasks_created']} putaway tasks"
    )
    print(f"datahub:  {result['datahub']}")

    return {"job_guid": job_guid, "proposal": proposal, "commit": result}


def canonical_by_meaning(proposal: dict, renames: dict[str, str]) -> dict[str, str]:
    """Re-key a proposal by the *original* column, so two runs are comparable."""
    back = {alias: original for original, alias in renames.items()}
    return {
        back.get(item["raw_column"], item["raw_column"]): item["canonical_field"]
        for item in proposal["mappings"]
    }


async def main() -> int:
    from app.main import create_app

    print("Ant WMS — Data Engineer Agent, end-to-end verification")
    print(f"DataHub:  {settings.datahub_gms_url}")
    print(f"Model:    gemini-2.5-flash on Vertex AI "
          f"(project {os.environ.get('GOOGLE_CLOUD_PROJECT', '?')}, "
          f"{os.environ.get('GOOGLE_CLOUD_LOCATION', '?')})")
    print(f"Fixture:  {FIXTURE}")

    build_client().test_connection()
    print("DataHub connection OK")

    original = FIXTURE.read_bytes()
    renamed = rename_columns(original, RENAMED_HEADERS)
    print("\nRun 2's header row:")
    print("  " + renamed.decode().splitlines()[0])

    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://verify"
    ) as client:
        setup = await client.post("/auth/setup-test-tenant", timeout=120.0)
        setup.raise_for_status()
        payload = setup.json()
        tenant_guid = payload["tenant"]["guid"]
        headers = {"Authorization": f"Bearer {payload['access_token']}"}
        print(f"\ntenant: {tenant_guid}")

        warehouse = await client.post(
            "/api/nwms/warehouses",
            json={"name": "Data Engineer Agent verification"},
            headers=headers,
            timeout=120.0,
        )
        warehouse.raise_for_status()
        warehouse_guid = warehouse.json()["guid"]

        first = await run_import(
            client, headers, warehouse_guid, "dummy_inventory_sample.csv", original,
            "RUN 1 — canonical headers (sanity check)",
        )
        second = await run_import(
            client, headers, warehouse_guid, "dummy_inventory_renamed.csv", renamed,
            "RUN 2 — renamed headers (the real test)",
        )

    # -- the three claims ---------------------------------------------------

    rule("DEFINITION OF DONE")

    run1 = canonical_by_meaning(first["proposal"], {})
    run2 = canonical_by_meaning(second["proposal"], RENAMED_HEADERS)

    print("\n(a) both runs map equivalent columns to the same canonical field\n")
    print(f"    {'source column':<20} {'run 1':<18} {'run 2':<18} same?")
    agreed = True
    for column in RENAMED_HEADERS:
        left, right = run1.get(column, "—"), run2.get(column, "—")
        same = left == right and left != "—"
        agreed = agreed and same
        print(f"    {column:<20} {left:<18} {right:<18} {'yes' if same else 'NO'}")

    note = second["proposal"]["prior_mapping_note"]
    prior_urns = second["proposal"]["prior_raw_upload_urns"]
    searched = [
        call for call in second["proposal"]["tool_calls"]
        if call["tool"] in {"search", "get_entities", "search_documents", "grep_documents"}
    ]
    run1_urn = str(raw_upload_dataset_urn(tenant_guid, first["job_guid"]))
    found_run1 = any(run1_urn in call["result_preview"] for call in searched) or any(
        run1_urn == urn for urn in prior_urns
    )

    print("\n(b) run 2 is visibly informed by run 1\n")
    print(f"    run 1's raw upload URN: {run1_urn}")
    print(f"    run 2 made {len(searched)} catalog read(s) before answering")
    print(f"    run 2 cited prior uploads: {prior_urns}")
    print(f"    run 1's URN appears in run 2's tool results/citations: {found_run1}")
    print(f"    prior_mapping_note: {note}")

    print("\n(c) both runs are inspectable in the DataHub UI\n")
    for label, result in (("run 1", first), ("run 2", second)):
        urn = str(raw_upload_dataset_urn(tenant_guid, result["job_guid"]))
        print(f"    {label}: {DATAHUB_UI}/dataset/{urn}/Lineage")
        print(f"           edges={result['commit']['datahub']['lineage_edges']} "
              f"into {result['commit']['datahub']['lineage_targets']} "
              f"status={result['commit']['datahub']['status']}")
    print(f"\n    downstream: {DATAHUB_UI}/dataset/"
          "urn:li:dataset:(urn:li:dataPlatform:postgres,app_nwms_product,PROD)/Lineage")

    both_published = all(
        result["commit"]["datahub"]["status"] == "ok" for result in (first, second)
    )

    rule()
    print(f"(a) same canonical fields across both runs : {'PASS' if agreed else 'FAIL'}")
    print(f"(b) run 2 informed by run 1                : {'PASS' if found_run1 else 'FAIL'}")
    print(f"(c) lineage published for both runs        : {'PASS' if both_published else 'FAIL'}")
    return 0 if (agreed and found_run1 and both_published) else 1


if __name__ == "__main__":
    # The agent logs every tool call it makes at INFO; that trace is half the
    # point of running this.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "urllib3", "google_genai", "datahub"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    sys.exit(asyncio.run(main()))
