"""End-to-end check of the Code Generation extension (agent_specifications.md §3).

Like `verify_data_engineer_agent`, this is the check the automated suite
deliberately does not contain: real DataHub, real Supabase, real Supabase
Storage. No model is involved — §3 is entirely deterministic, so the mapping is
supplied directly rather than proposed, which is exactly what the wizard does
once a human has confirmed one. Run it from the backend directory with the venv
active::

    python -m app.scripts.verify_code_generation

What it proves:

  (a) the generated script exists in storage, is recorded on the job, and is
      real Python that reproduces *this* import's mapping;
  (b) the transform is a first-class process entity whose page carries the
      confidence scores and the script path;
  (c) the lineage is three hops — raw upload → transform → canonical tables —
      with no surviving direct edge, and each mapped column keeps its own
      field-level edge through the process node.

It drives the FastAPI app in-process (no uvicorn needed) so every request goes
through the same routers, services and dependencies a browser would hit.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import sys
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from datahub.metadata.schema_classes import (
    DataJobInfoClass,
    DataJobInputOutputClass,
)

from app.agents.datahub_client import (
    build_client,
    dataset_urn,
    import_transform_job_urn,
    raw_upload_dataset_urn,
)
from app.config import settings
from app.services.storage_service import StorageService

# test-data/ sits at the project root, outside the ant-wms git repo.
FIXTURE = Path(__file__).resolve().parents[4] / "test-data" / "dummy_inventory_sample.csv"

DATAHUB_UI = "http://localhost:9002"

# Deliberately non-canonical headers, so the generated script has actual renames
# to record rather than a list of identities.
RENAMES = {
    "sku": "SKU",
    "name": "Product Name",
    "description": "Desc",
    "category": "Cat",
    "unit_cost": "Unit Cost ($)",
    "reorder_point": "Reorder Pt",
    "quantity_on_hand": "Qty On Hnd",
}

MAPPING = {
    "SKU": "sku",
    "Product Name": "name",
    "Desc": "description",
    "Cat": "category",
    "Unit Cost ($)": "unit_cost",
    "Reorder Pt": "reorder_point",
    "Qty On Hnd": "quantity_on_hand",
    "Bin": "location_code",
    "Supplier Note": None,  # left unmapped on purpose — it must show up as ignored
}


def rule(text: str = "") -> None:
    print()
    print("=" * 78)
    if text:
        print(text)
        print("=" * 78)


def prepare_fixture(raw: bytes) -> bytes:
    """Rename the headers and add the two columns the mapping needs to be interesting.

    `Bin` names a location that does not exist, which is the warning path: the
    stock still imports, unlocated, and the generated script has to say so.
    """
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    rows[0] = [RENAMES.get(header, header) for header in rows[0]] + ["Bin", "Supplier Note"]
    for index, row in enumerate(rows[1:], start=1):
        rows[index] = row + ["Z-99-99-99", f"note {index}"]

    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    return buffer.getvalue().encode("utf-8")


async def run_import(client: AsyncClient, headers: dict, warehouse_guid: str, content: bytes):
    rule("upload → validate (mapping confirmed by hand) → commit")

    upload = await client.post(
        "/api/nwms/data-import-jobs/upload",
        headers=headers,
        data={"warehouse_guid": warehouse_guid},
        files={"file": ("codegen_verification.csv", content, "text/csv")},
        timeout=120.0,
    )
    upload.raise_for_status()
    job_guid = upload.json()["job_guid"]
    print(f"\nuploaded as job {job_guid}")
    print(f"columns:  {upload.json()['headers']}")

    validated = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/validate",
        headers=headers,
        json={"mapping": MAPPING},
        timeout=120.0,
    )
    validated.raise_for_status()
    findings = validated.json()
    print(
        f"validate: {findings['total_rows']} rows, {findings['valid_rows']} valid, "
        f"{findings['invalid_rows']} invalid, {findings['warning_rows']} with warnings"
    )

    committed = await client.post(
        f"/api/nwms/data-import-jobs/{job_guid}/commit", headers=headers, timeout=300.0
    )
    committed.raise_for_status()
    result = committed.json()
    print(
        f"commit:   {result['imported']} imported, {result['products_created']} products "
        f"created, {result['putaway_tasks_created']} putaway tasks"
    )
    print(f"datahub:  {json.dumps(result['datahub'], indent=10)}")
    return job_guid, result


async def main() -> int:
    from app.main import create_app

    print("Ant WMS — Code Generation extension, end-to-end verification")
    print(f"DataHub:  {settings.datahub_gms_url}")
    print(f"Fixture:  {FIXTURE}")

    graph_client = build_client()
    graph_client.test_connection()
    print("DataHub connection OK")

    content = prepare_fixture(FIXTURE.read_bytes())
    print("\nHeader row under test:")
    print("  " + content.decode().splitlines()[0])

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
            json={"name": "Code generation verification"},
            headers=headers,
            timeout=120.0,
        )
        warehouse.raise_for_status()
        warehouse_guid = warehouse.json()["guid"]

        job_guid, result = await run_import(client, headers, warehouse_guid, content)

        job = await client.get(
            f"/api/nwms/data-import-jobs/{job_guid}", headers=headers, timeout=120.0
        )
        job.raise_for_status()
        job_row = job.json()

        # -- (a) the script ------------------------------------------------
        rule("(a) THE GENERATED SCRIPT")
        script_path = job_row["generated_script_path"]
        print(f"\ngenerated_script_path on the job row: {script_path}")
        script = (await StorageService().download(script_path)).decode("utf-8")

    ok = True

    compile(script, script_path, "exec")
    print(f"downloaded {len(script.splitlines())} lines from storage; it compiles")
    print("\n--- the generated mapping and casts (first 12 lines of each block)")
    for marker in ("COLUMN_MAPPING = {", "def cast(values):"):
        start = script.index(marker)
        print("\n" + "\n".join(script[start:].splitlines()[:12]))

    for expected in ("'SKU': 'sku',", "'Qty On Hnd': 'quantity_on_hand',", "'Bin': 'location_code',"):
        if expected not in script:
            print(f"  MISSING from the script: {expected}")
            ok = False

    # -- (b) the process entity -------------------------------------------
    rule("(b) THE PROCESS ENTITY")
    job_urn = str(import_transform_job_urn(tenant_guid, job_guid))
    print(f"\nprocess_urn on the job row: {job_row['process_urn']}")
    print(f"expected:                   {job_urn}")
    ok = ok and job_row["process_urn"] == job_urn

    info = graph_client._graph.get_aspect(job_urn, DataJobInfoClass)
    if info is None:
        print("  NOT FOUND in DataHub")
        ok = False
    else:
        properties = info.customProperties or {}
        print(f"\nname:        {info.name}")
        for key in ("generated_by", "generated_at", "script_path", "confidence_basis"):
            print(f"{key + ':':<13}{properties.get(key)}")
        print(f"{'confidence_scores:':<13}\n  {properties.get('confidence_scores')}")
        if properties.get("script_path") != script_path:
            print("  script_path on the entity does not match the job row")
            ok = False

    # -- (c) the routed lineage -------------------------------------------
    rule("(c) THE LINEAGE, THREE HOPS")
    raw_urn = str(raw_upload_dataset_urn(tenant_guid, job_guid))
    io_aspect = graph_client._graph.get_aspect(job_urn, DataJobInputOutputClass)
    if io_aspect is None:
        print("  the process entity has no dataJobInputOutput aspect")
        ok = False
    else:
        print(f"\ninputs  ({len(io_aspect.inputDatasets)}):")
        for urn in io_aspect.inputDatasets:
            print(f"  {urn}")
        print(f"outputs ({len(io_aspect.outputDatasets)}):")
        for urn in io_aspect.outputDatasets:
            print(f"  {urn}")

        expected_outputs = {
            str(dataset_urn("app_nwms_product")),
            str(dataset_urn("app_nwms_inventory")),
        }
        if list(io_aspect.inputDatasets) != [raw_urn]:
            print(f"  expected exactly one input, {raw_urn}")
            ok = False
        if set(io_aspect.outputDatasets) != expected_outputs:
            print(f"  expected outputs {expected_outputs}")
            ok = False

        fine_grained = io_aspect.fineGrainedLineages or []
        print(f"\ncolumn-level edges through the process node ({len(fine_grained)}):")
        for lineage in fine_grained:
            upstream = (lineage.upstreams or ["?"])[0].split(",")[-1].rstrip(")")
            downstream = (lineage.downstreams or ["?"])[0]
            table = downstream.split("dataPlatform:postgres,")[-1].split(",")[0]
            column = downstream.split(",")[-1].rstrip(")")
            print(f"  {upstream:<20} → {table}.{column}   [{lineage.transformOperation}]")
        if len(fine_grained) != 8:
            print("  expected 8 column edges (one per mapped column)")
            ok = False

    # The direct edge Section 2 used to write must be gone: the raw upload's
    # only downstream should be the process node.
    downstream = graph_client._graph.execute_graphql(
        """
        query($urn: String!) {
          searchAcrossLineage(
            input: {urn: $urn, direction: DOWNSTREAM, query: "*", start: 0, count: 20,
                    types: [DATASET, DATA_JOB]}
          ) { searchResults { degree entity { urn type } } }
        }
        """,
        variables={"urn": raw_urn},
    )
    results = (downstream.get("searchAcrossLineage") or {}).get("searchResults") or []
    print("\ndownstream of the raw upload, by degree:")
    for item in sorted(results, key=lambda r: r["degree"]):
        print(f"  degree {item['degree']}: {item['entity']['type']:<10} {item['entity']['urn']}")

    by_urn = {item["entity"]["urn"]: item["degree"] for item in results}
    if by_urn.get(job_urn) != 1:
        print("  the process node is not the raw upload's first downstream hop")
        ok = False
    for table in ("app_nwms_product", "app_nwms_inventory"):
        table_urn = str(dataset_urn(table))
        if by_urn.get(table_urn) != 2:
            print(f"  {table} is not two hops from the raw upload (got {by_urn.get(table_urn)})")
            ok = False

    rule("VERDICT: " + ("PASS" if ok else "FAIL"))
    print(f"\nRaw upload:  {DATAHUB_UI}/dataset/{raw_urn}/Lineage")
    print(f"Transform:   {DATAHUB_UI}/tasks/{job_urn}/Lineage")
    print(f"Properties:  {DATAHUB_UI}/tasks/{job_urn}/Properties")
    return 0 if ok else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    sys.exit(asyncio.run(main()))
