"""The deterministic halves of the GRN Data Engineer Agent.

Three things are under test, and none of them is the LLM:

* parsing and validating the agent's reply against the file's real headers;
* the service's split of labour on unknown SKUs — the agent judges create-or-skip,
  Postgres decides which SKUs are actually unknown and on which rows;
* the DataHub writes that follow a confirmed mapping, exercised against a
  recording fake client rather than a live instance.

The reasoning step is verified separately, end to end, against the real DataHub
and Vertex AI — see `scripts/verify_grn_import.py`. Putting a live LLM call in
this suite would make it slow, costly and non-deterministic for no gain.
"""

import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.data_engineer.grn_propose_mapping import (
    ColumnMapping,
    GrnMappingProposal,
    ProposalParseError,
    UnknownSkuProposal,
    build_prompt,
    parse_proposal,
)
from app.agents.datahub_client import dataset_urn, raw_upload_dataset_urn
from app.models.app_nwms_product_model import Product
from app.services.storage_service import StorageService

BASE = "/api/nwms/grn-import-jobs"

HEADERS = ["Item Code", "Description", "Lot", "Best Before", "Qty Recd", "Bin"]

CSV_CONTENT = b"""Item Code,Description,Lot,Best Before,Qty Recd,Bin
KNOWN-1,Known One,L-1,2027-01-31,10,A-01-01-01
KNOWN-2,Known Two,,,5,
NEW-1,Brand New Thing,,,7,
NEW-1,Brand New Thing,,,3,
TYPO-1,Typoed Thing,,,4,
"""

MAPPING = {
    "Item Code": "sku",
    "Description": "product_name",
    "Lot": "batch_number",
    "Best Before": "expiration_date",
    "Qty Recd": "quantity_received",
    "Bin": "location_code",
}


# ---------------------------------------------------------------------------
# Parsing the agent's reply (no LLM involved)
# ---------------------------------------------------------------------------


def test_parse_proposal_reads_the_fenced_block():
    reply = """\
I read app_nwms_grn_item's schema and found a prior GRN upload for this tenant.

```json
{
  "mappings": [
    {"raw_column": "Item Code", "canonical_field": "sku", "confidence": 0.97, "rationale": "Supplier's product code."},
    {"raw_column": "Qty Recd", "canonical_field": "quantity_received", "confidence": 0.92, "rationale": "Abbreviation of quantity received."}
  ],
  "unmatched_columns": [{"raw_column": "Bin", "reason": "Values are not bin codes."}],
  "unknown_sku_proposals": [
    {"sku": "NEW-1", "action": "create", "rationale": "Same format as existing SKUs."}
  ],
  "prior_mapping_note": "Reused raw_upload.t.j",
  "prior_raw_upload_urns": ["urn:li:dataset:(urn:li:dataPlatform:file,raw_upload.t.j,PROD)"],
  "overall_confidence": 0.93
}
```
"""
    proposal = parse_proposal(reply, ["Item Code", "Qty Recd", "Bin"])

    assert [m.canonical_field for m in proposal.mappings] == ["sku", "quantity_received"]
    assert [u.raw_column for u in proposal.unmatched_columns] == ["Bin"]
    assert proposal.prior_mapping_note == "Reused raw_upload.t.j"
    assert proposal.overall_confidence == pytest.approx(0.93)
    # The prose survives so the wizard can show the agent's reasoning.
    assert "prior GRN upload" in proposal.narrative
    # And the result is directly usable as /validate's request body.
    assert proposal.as_mapping_json() == {
        "Item Code": "sku",
        "Qty Recd": "quantity_received",
        "Bin": None,
    }
    assert [(p.sku, p.action) for p in proposal.unknown_sku_proposals] == [
        ("NEW-1", "create")
    ]


def test_parse_proposal_rejects_what_the_file_does_not_contain():
    """A hallucinated column, an unknown canonical field, a doubly-claimed target
    and a forgotten column must never reach /validate, which would answer with a
    confusing 400 rather than pointing at the agent."""
    reply = """```json
{
  "mappings": [
    {"raw_column": "Item Code", "canonical_field": "sku", "confidence": 0.9},
    {"raw_column": "Ghost Column", "canonical_field": "batch_number", "confidence": 0.9},
    {"raw_column": "Description", "canonical_field": "unit_cost", "confidence": 0.9},
    {"raw_column": "Lot", "canonical_field": "sku", "confidence": 0.5}
  ],
  "unmatched_columns": []
}
```"""
    proposal = parse_proposal(reply, ["Item Code", "Description", "Lot", "Bin"])

    assert [(m.raw_column, m.canonical_field) for m in proposal.mappings] == [
        ("Item Code", "sku")
    ]
    # `unit_cost` is an *inventory* canonical field, not a goods-receipt one — the
    # two agents map onto different schemas and the parser holds that line.
    assert {u.raw_column for u in proposal.unmatched_columns} == {
        "Description",
        "Lot",
        "Bin",
    }


def test_parse_proposal_drops_an_unknown_sku_action_outside_the_contract():
    """`CommitRequest` accepts create or skip. Nothing else can be carried out,
    and coercing a third answer into one of the two would invent a product on a
    recommendation the agent never made."""
    reply = """```json
{
  "mappings": [{"raw_column": "Item Code", "canonical_field": "sku", "confidence": 0.9}],
  "unmatched_columns": [],
  "unknown_sku_proposals": [
    {"sku": "NEW-1", "action": "map_to_existing", "rationale": "Looks like KNOWN-1."},
    {"sku": "NEW-2", "action": "skip", "rationale": "Placeholder value."}
  ]
}
```"""
    proposal = parse_proposal(reply, ["Item Code"])
    assert [(p.sku, p.action) for p in proposal.unknown_sku_proposals] == [
        ("NEW-2", "skip")
    ]


def test_parse_proposal_discards_unknown_skus_when_a_po_is_linked():
    """Belt to the instruction's braces.

    A PO-linked upload has its unknown-SKU question answered by matching, so a
    recommendation surviving into the response would offer a human a choice the
    match is about to overrule.
    """
    reply = """```json
{
  "mappings": [{"raw_column": "Item Code", "canonical_field": "sku", "confidence": 0.9}],
  "unmatched_columns": [],
  "unknown_sku_proposals": [{"sku": "NEW-1", "action": "create", "rationale": "New."}]
}
```"""
    proposal = parse_proposal(reply, ["Item Code"], propose_unknown_skus=False)
    assert proposal.unknown_sku_proposals == []


def test_parse_proposal_normalises_percentage_confidence():
    reply = '```json\n{"mappings": [{"raw_column": "Item Code", "canonical_field": "sku", "confidence": 95}], "unmatched_columns": []}\n```'
    proposal = parse_proposal(reply, ["Item Code"])
    assert proposal.mappings[0].confidence == pytest.approx(0.95)


def test_parse_proposal_repairs_malformed_json():
    """json_repair is the whole reason this works without output_schema."""
    reply = """```json
{
  "mappings": [
    {"raw_column": "Item Code", "canonical_field": "sku", "confidence": 0.9,},
  ],
  "unmatched_columns": [],
}
```"""
    proposal = parse_proposal(reply, ["Item Code"])
    assert proposal.mappings[0].canonical_field == "sku"


def test_parse_proposal_raises_when_there_is_no_proposal():
    with pytest.raises(ProposalParseError):
        parse_proposal("I could not work out what these columns mean.", ["Item Code"])


def test_prompt_carries_sample_values_and_the_tenants_known_skus():
    prompt = build_prompt(
        tenant_guid="t",
        job_guid="j",
        filename="delivery.csv",
        headers=["Bin", "Qty Recd"],
        sample_rows=[["A-01-01-01", "40"], ["A-01-01-02", "25"]],
        known_skus=["KNOWN-1", "KNOWN-2"],
        total_known_skus=2,
    )
    assert "'A-01-01-01'" in prompt
    assert "'Qty Recd'" in prompt
    # The known-SKU list is what makes "new product" vs "typo" a judgement rather
    # than a guess.
    assert "`KNOWN-1`" in prompt
    assert "Linked purchase order: none" in prompt


def test_prompt_states_the_linked_po_and_omits_the_sku_list():
    """With a PO linked there is no create-or-skip judgement to make, so the SKU
    context is dead weight in the prompt."""
    prompt = build_prompt(
        tenant_guid="t",
        job_guid="j",
        filename="delivery.csv",
        headers=["Qty Recd"],
        sample_rows=[["40"]],
        po_number="PO-10001",
        known_skus=["KNOWN-1"],
        total_known_skus=1,
    )
    assert "PO-10001" in prompt
    assert "receiving exception" in prompt
    assert "KNOWN-1" not in prompt


# ---------------------------------------------------------------------------
# The propose-mapping endpoint (agent stubbed — the reasoning is verified live)
# ---------------------------------------------------------------------------


@pytest.fixture
def fake_storage(monkeypatch):
    store: dict[str, bytes] = {}

    async def upload(self, path, content, content_type="application/octet-stream"):
        store[path] = content
        return path

    async def download(self, path):
        return store[path]

    async def delete(self, path):
        store.pop(path, None)

    monkeypatch.setattr(StorageService, "upload", upload)
    monkeypatch.setattr(StorageService, "download", download)
    monkeypatch.setattr(StorageService, "delete", delete)
    return store


@pytest.fixture
def stub_agent(monkeypatch):
    """Stand in for the LLM turn, recording what the service asked it.

    Returns a `calls` list plus a setter for the proposal to hand back. What is
    under test is everything around the model — which prompt inputs the service
    assembles, and what it does with the reply — so the reply is a fixture value
    rather than a live generation.
    """
    calls: list[dict] = []
    box: dict[str, GrnMappingProposal] = {
        "proposal": GrnMappingProposal(
            mappings=[
                ColumnMapping(raw_column=column, canonical_field=field, confidence=0.9)
                for column, field in MAPPING.items()
            ]
        )
    }

    async def fake_propose(**kwargs):
        calls.append(kwargs)
        return box["proposal"].model_copy(deep=True)

    monkeypatch.setattr(
        "app.agents.data_engineer.grn_propose_mapping.propose_grn_mapping",
        fake_propose,
    )
    return {"calls": calls, "box": box}


@pytest_asyncio.fixture
async def context(client: AsyncClient, db_session: AsyncSession):
    """A tenant with a warehouse, a supplier, and two known products."""
    setup = await client.post("/auth/setup-test-tenant")
    body = setup.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    tenant_guid = uuid.UUID(body["tenant"]["guid"])

    warehouse = await client.post(
        "/api/nwms/warehouses", headers=headers, json={"name": "GRN Agent WH"}
    )
    warehouse_guid = warehouse.json()["guid"]

    supplier = await client.post(
        "/api/nwms/entities",
        headers=headers,
        json={"entity_type": "SUPPLIER", "name": "Agent Supplies"},
    )

    products = {}
    for sku in ("KNOWN-1", "KNOWN-2"):
        product = Product(tenant_guid=tenant_guid, sku=sku, name=sku.title())
        db_session.add(product)
        await db_session.commit()
        await db_session.refresh(product)
        products[sku] = str(product.guid)

    return {
        "headers": headers,
        "tenant_guid": tenant_guid,
        "warehouse_guid": warehouse_guid,
        "supplier_guid": supplier.json()["guid"],
        "products": products,
    }


async def _po_for(client: AsyncClient, context, sku: str, quantity: int) -> dict:
    po = (
        await client.post(
            "/api/nwms/purchase-orders",
            headers=context["headers"],
            json={
                "supplier_entity_guid": context["supplier_guid"],
                "warehouse_guid": context["warehouse_guid"],
            },
        )
    ).json()
    await client.post(
        "/api/nwms/purchase-order-items",
        headers=context["headers"],
        json={
            "po_guid": po["guid"],
            "product_guid": context["products"][sku],
            "quantity_ordered": quantity,
        },
    )
    finalized = await client.post(
        f"/api/nwms/purchase-orders/{po['guid']}/finalize", headers=context["headers"]
    )
    return finalized.json()


async def _upload(client, context, po_number: str | None = None, content=CSV_CONTENT):
    data = {"warehouse_guid": context["warehouse_guid"]}
    if po_number is not None:
        data["po_number"] = po_number
    response = await client.post(
        f"{BASE}/upload",
        headers=context["headers"],
        data=data,
        files={"file": ("delivery.csv", content, "text/csv")},
    )
    assert response.status_code == 201, response.text
    return response.json()["job_guid"]


@pytest.mark.asyncio
async def test_propose_mapping_returns_a_mapping_validate_accepts(
    client: AsyncClient, context, fake_storage, stub_agent
):
    """The proposal's whole job is to be the next request's body, unedited."""
    job_guid = await _upload(client, context)

    response = await client.post(
        f"{BASE}/{job_guid}/propose-mapping", headers=context["headers"]
    )
    assert response.status_code == 200, response.text
    payload = response.json()

    assert payload["mapping"] == MAPPING
    assert payload["po_guid"] is None
    assert {m["raw_column"] for m in payload["mappings"]} == set(HEADERS)

    # Handed straight back to /validate it must be accepted as-is.
    validated = await client.post(
        f"{BASE}/{job_guid}/validate",
        headers=context["headers"],
        json={"mapping": payload["mapping"]},
    )
    assert validated.status_code == 200, validated.text

    # The agent saw the real headers and sample rows, not just the filename.
    call = stub_agent["calls"][0]
    assert call["headers"] == HEADERS
    assert call["sample_rows"][0][0] == "KNOWN-1"


@pytest.mark.asyncio
async def test_propose_mapping_persists_nothing(
    client: AsyncClient, context, fake_storage, stub_agent, db_session: AsyncSession
):
    """A proposal is a suggestion. /validate still owns the confirmed mapping."""
    from app.models.app_nwms_grn_import_job_model import GrnImportJob

    job_guid = await _upload(client, context)
    await client.post(f"{BASE}/{job_guid}/propose-mapping", headers=context["headers"])

    job = await db_session.get(GrnImportJob, uuid.UUID(job_guid))
    await db_session.refresh(job)
    assert job.mapping_json is None
    assert job.status == "uploaded"


@pytest.mark.asyncio
async def test_unknown_sku_proposals_are_expanded_to_the_rows_commit_accepts(
    client: AsyncClient, context, fake_storage, stub_agent
):
    """The split of labour: the agent judges, Postgres decides which rows.

    NEW-1 appears on two rows of the file, so one per-SKU recommendation has to
    become two entries in the row-keyed map /commit takes.
    """
    stub_agent["box"]["proposal"].unknown_sku_proposals = [
        UnknownSkuProposal(sku="NEW-1", action="create", rationale="Well-formed code."),
        UnknownSkuProposal(sku="TYPO-1", action="skip", rationale="Looks like a typo."),
    ]
    job_guid = await _upload(client, context)

    payload = (
        await client.post(
            f"{BASE}/{job_guid}/propose-mapping", headers=context["headers"]
        )
    ).json()

    by_sku = {p["sku"]: p for p in payload["unknown_sku_proposals"]}
    assert by_sku["NEW-1"]["rows"] == [4, 5]
    assert by_sku["TYPO-1"]["rows"] == [6]
    assert payload["unknown_sku_resolutions"] == {
        "4": "create",
        "5": "create",
        "6": "skip",
    }

    # The agent was given this tenant's existing SKUs as context for that call.
    call = stub_agent["calls"][0]
    assert sorted(call["known_skus"]) == ["KNOWN-1", "KNOWN-2"]
    assert call["po_number"] is None


@pytest.mark.asyncio
async def test_a_proposal_for_a_sku_that_actually_resolves_is_dropped(
    client: AsyncClient, context, fake_storage, stub_agent
):
    """KNOWN-1 exists, so "create it" is not a near-miss — it means the agent was
    reasoning about a SKU the file does not raise a question about."""
    stub_agent["box"]["proposal"].unknown_sku_proposals = [
        UnknownSkuProposal(sku="KNOWN-1", action="create"),
        UnknownSkuProposal(sku="NEW-1", action="create"),
    ]
    job_guid = await _upload(client, context)

    payload = (
        await client.post(
            f"{BASE}/{job_guid}/propose-mapping", headers=context["headers"]
        )
    ).json()

    assert [p["sku"] for p in payload["unknown_sku_proposals"]] == ["NEW-1"]


@pytest.mark.asyncio
async def test_no_unknown_sku_proposal_when_a_po_is_linked(
    client: AsyncClient, context, fake_storage, stub_agent
):
    """Matching answers this question deterministically, so nothing would read a
    recommendation — an unmatched SKU becomes a receiving exception, full stop."""
    po = await _po_for(client, context, "KNOWN-1", 100)
    # The stub volunteers proposals anyway, which is exactly the case worth
    # guarding: the guarantee must not depend on the model having complied.
    stub_agent["box"]["proposal"].unknown_sku_proposals = [
        UnknownSkuProposal(sku="NEW-1", action="create")
    ]
    job_guid = await _upload(client, context, po_number=po["po_number"])

    payload = (
        await client.post(
            f"{BASE}/{job_guid}/propose-mapping", headers=context["headers"]
        )
    ).json()

    assert payload["unknown_sku_proposals"] == []
    assert payload["unknown_sku_resolutions"] == {}
    assert payload["po_guid"] == po["guid"]
    # Still a full column mapping — only the second question was suppressed.
    assert payload["mapping"] == MAPPING

    # And the agent was told which PO, without the now-pointless SKU context.
    call = stub_agent["calls"][0]
    assert call["po_number"] == po["po_number"]
    assert call["known_skus"] == []


@pytest.mark.asyncio
async def test_proposing_after_commit_is_a_conflict(
    client: AsyncClient, context, fake_storage, stub_agent
):
    job_guid = await _upload(client, context)
    await client.post(
        f"{BASE}/{job_guid}/validate",
        headers=context["headers"],
        json={"mapping": MAPPING},
    )
    assert (
        await client.post(
            f"{BASE}/{job_guid}/commit",
            headers=context["headers"],
            json={"unknown_sku_resolutions": {}},
        )
    ).status_code == 200

    response = await client.post(
        f"{BASE}/{job_guid}/propose-mapping", headers=context["headers"]
    )
    assert response.status_code == 409
    assert "already been committed" in response.json()["detail"]


@pytest.mark.asyncio
async def test_an_agent_that_answers_out_of_shape_is_a_bad_gateway(
    client: AsyncClient, context, fake_storage, monkeypatch
):
    """The human can still map by hand, so this is an upstream failure rather
    than a bad request."""

    async def explode(**kwargs):
        raise ProposalParseError("The agent produced no final response.")

    monkeypatch.setattr(
        "app.agents.data_engineer.grn_propose_mapping.propose_grn_mapping", explode
    )
    job_guid = await _upload(client, context)

    response = await client.post(
        f"{BASE}/{job_guid}/propose-mapping", headers=context["headers"]
    )
    assert response.status_code == 502


# ---------------------------------------------------------------------------
# DataHub writes on commit (§2 step 8)
# ---------------------------------------------------------------------------


async def _commit(client, context, po_number: str | None = None):
    job_guid = await _upload(client, context, po_number=po_number)
    await client.post(
        f"{BASE}/{job_guid}/validate",
        headers=context["headers"],
        json={"mapping": MAPPING},
    )
    response = await client.post(
        f"{BASE}/{job_guid}/commit",
        headers=context["headers"],
        json={"unknown_sku_resolutions": {"4": "create"}},
    )
    assert response.status_code == 200, response.text
    return job_guid, response.json()


@pytest.mark.asyncio
async def test_commit_publishes_the_raw_upload_and_its_findings(
    client: AsyncClient, context, fake_storage, fake_datahub
):
    job_guid, payload = await _commit(client, context)
    expected_urn = str(raw_upload_dataset_urn(context["tenant_guid"], job_guid))

    raw = next(
        d
        for d in fake_datahub.upserted_of_type("Dataset")
        if str(d.urn) == expected_urn
    )
    assert {field.field_path for field in raw.schema} == set(HEADERS)
    assert raw.custom_properties["import_job_guid"] == job_guid
    # What lets a later GRN import tell this upload apart from an inventory one.
    assert raw.custom_properties["import_kind"] == "grn"
    assert raw.custom_properties["grn_number"] == payload["grn_number"]
    assert '"Qty Recd": "quantity_received"' in raw.custom_properties["mapping_json"]

    owners = {owner.owner: owner.typeUrn or owner.type for owner in raw.owners}
    assert owners["urn:li:corpuser:ant-wms-data-engineer-agent"] == (
        "urn:li:ownershipType:ant-wms-ai-agent"
    )

    documents = fake_datahub.upserted_of_type("Document")
    assert len(documents) == 1
    body = documents[0].text
    assert "Confirmed column mapping" in body
    assert "`Qty Recd` | `quantity_received`" in body
    # An off-PO receipt says so explicitly rather than leaving the section out —
    # "no PO was linked" and "every line matched" produce identical stock.
    assert "No purchase order was linked" in body
    assert [str(asset) for asset in documents[0].related_assets] == [expected_urn]

    assert payload["datahub"]["status"] == "ok"
    assert payload["datahub"]["raw_dataset_urn"] == expected_urn


@pytest.mark.asyncio
async def test_commit_writes_column_lineage_into_the_grn_item_table(
    client: AsyncClient, context, fake_storage, fake_datahub
):
    """No code-generation step exists on this path, so the edge is written
    directly — leaving it out would catalogue the upload but disconnect it."""
    job_guid, payload = await _commit(client, context)

    raw_urn = str(raw_upload_dataset_urn(context["tenant_guid"], job_guid))
    grn_item_urn = str(dataset_urn("app_nwms_grn_item"))

    lineage = next(
        mcp
        for mcp in fake_datahub.mcps
        if type(mcp.aspect).__name__ == "UpstreamLineageClass"
        and str(mcp.entityUrn) == grn_item_urn
    )
    assert [str(u.dataset) for u in lineage.aspect.upstreams] == [raw_urn]
    # The convenience wrapper writes auditStamp.time=0; this project has fixed
    # that twice already (Log-5, Log-6).
    assert lineage.aspect.upstreams[0].auditStamp.time > 0

    edges = {
        (edge.upstreams[0], edge.downstreams[0])
        for edge in lineage.aspect.fineGrainedLineages
    }
    assert edges == {
        (
            f"urn:li:schemaField:({raw_urn},Item Code)",
            f"urn:li:schemaField:({grn_item_urn},product_guid)",
        ),
        (
            f"urn:li:schemaField:({raw_urn},Lot)",
            f"urn:li:schemaField:({grn_item_urn},batch_number)",
        ),
        (
            f"urn:li:schemaField:({raw_urn},Best Before)",
            f"urn:li:schemaField:({grn_item_urn},expiration_date)",
        ),
        (
            f"urn:li:schemaField:({raw_urn},Qty Recd)",
            f"urn:li:schemaField:({grn_item_urn},quantity_received)",
        ),
        # A bin code feeds the FK it resolves to, not a column named after itself.
        (
            f"urn:li:schemaField:({raw_urn},Bin)",
            f"urn:li:schemaField:({grn_item_urn},target_location_guid)",
        ),
    }
    # `Description` is absent on purpose: product_name lands on app_nwms_product,
    # and only on rows where an unknown SKU was created.
    assert payload["datahub"]["lineage_edges"] == 5
    assert payload["datahub"]["lineage_targets"] == ["app_nwms_grn_item"]


@pytest.mark.asyncio
async def test_an_earlier_uploads_lineage_survives_a_later_one(
    client: AsyncClient, context, fake_storage, fake_datahub
):
    """app_nwms_grn_item is fed by every GRN import there has ever been, and
    UpstreamLineageClass is a whole-aspect overwrite — the Log-6 clobbering class
    of bug, on a different aspect."""
    from datahub.metadata.schema_classes import (
        AuditStampClass,
        DatasetLineageTypeClass,
        UpstreamClass,
        UpstreamLineageClass,
    )

    grn_item_urn = str(dataset_urn("app_nwms_grn_item"))
    earlier = "urn:li:dataset:(urn:li:dataPlatform:file,raw_upload.t.earlier,PROD)"
    fake_datahub._graph.aspect_responses[(grn_item_urn, UpstreamLineageClass)] = (
        UpstreamLineageClass(
            upstreams=[
                UpstreamClass(
                    dataset=earlier,
                    type=DatasetLineageTypeClass.TRANSFORMED,
                    auditStamp=AuditStampClass(time=1, actor="urn:li:corpuser:someone"),
                )
            ]
        )
    )

    job_guid, _payload = await _commit(client, context)
    raw_urn = str(raw_upload_dataset_urn(context["tenant_guid"], job_guid))

    lineage = next(
        mcp
        for mcp in fake_datahub.mcps
        if type(mcp.aspect).__name__ == "UpstreamLineageClass"
        and str(mcp.entityUrn) == grn_item_urn
    )
    assert {str(u.dataset) for u in lineage.aspect.upstreams} == {earlier, raw_urn}


@pytest.mark.asyncio
async def test_the_findings_document_records_the_match_split(
    client: AsyncClient, context, fake_storage, fake_datahub
):
    """A PO-linked import's catalog entry has to explain why some lines produced
    no stock, or the numbers look like data loss."""
    po = await _po_for(client, context, "KNOWN-1", 100)
    _job_guid, payload = await _commit(client, context, po_number=po["po_number"])

    assert payload["match_summary"]["exception_count"] > 0

    body = fake_datahub.upserted_of_type("Document")[0].text
    assert "Receiving exceptions held back" in body
    assert f"Linked purchase order: `{po['po_number']}`" in body
