"""Deterministic PO-vs-GRN 2-way matching (agent_specifications.md §9).

The centrepiece is one finalize call producing all three outcomes at once —
matched, quantity-variance and receiving-exception — because the thing worth
protecting is that they are decided independently per line and that only the
exception is held back from creating stock.
"""

import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_grn_item_model import GrnItem
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_purchase_order_item_model import PurchaseOrderItem
from app.models.app_nwms_purchase_order_model import PurchaseOrder
from app.models.app_nwms_putaway_task_model import PutawayTask


@pytest_asyncio.fixture
async def context(client: AsyncClient, db_session: AsyncSession):
    """A tenant with a warehouse, a supplier, and three products."""
    setup = await client.post("/auth/setup-test-tenant")
    body = setup.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    tenant_guid = uuid.UUID(body["tenant"]["guid"])

    warehouse = await client.post(
        "/api/nwms/warehouses", headers=headers, json={"name": "Main WH"}
    )
    warehouse_guid = warehouse.json()["guid"]

    supplier = await client.post(
        "/api/nwms/entities",
        headers=headers,
        json={"entity_type": "SUPPLIER", "name": "Acme Packaging"},
    )
    supplier_guid = supplier.json()["guid"]

    products = {}
    for sku, name in [
        ("SKU-A", "Widget A"),
        ("SKU-B", "Widget B"),
        ("SKU-C", "Widget C"),
    ]:
        product = Product(tenant_guid=tenant_guid, sku=sku, name=name)
        db_session.add(product)
        await db_session.commit()
        await db_session.refresh(product)
        products[sku] = str(product.guid)

    return {
        "headers": headers,
        "tenant_guid": tenant_guid,
        "warehouse_guid": warehouse_guid,
        "supplier_guid": supplier_guid,
        "products": products,
    }


async def _po_with_lines(client: AsyncClient, context, lines: dict[str, int]) -> dict:
    """Create a PO with {sku: quantity_ordered} lines and finalize it."""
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

    for sku, quantity in lines.items():
        response = await client.post(
            "/api/nwms/purchase-order-items",
            headers=context["headers"],
            json={
                "po_guid": po["guid"],
                "product_guid": context["products"][sku],
                "quantity_ordered": quantity,
            },
        )
        assert response.status_code == 201, response.text

    finalized = await client.post(
        f"/api/nwms/purchase-orders/{po['guid']}/finalize", headers=context["headers"]
    )
    assert finalized.status_code == 200
    return finalized.json()


async def _grn_with_lines(
    client: AsyncClient, context, lines: dict[str, int], po_guid: str | None = None
) -> dict:
    """Create a GRN with {sku: quantity_received} lines, optionally linked to a PO."""
    payload = {"warehouse_guid": context["warehouse_guid"]}
    if po_guid is not None:
        payload["po_guid"] = po_guid
    grn = (
        await client.post("/api/nwms/grns", headers=context["headers"], json=payload)
    ).json()

    for sku, quantity in lines.items():
        response = await client.post(
            "/api/nwms/grn-items",
            headers=context["headers"],
            json={
                "grn_guid": grn["guid"],
                "product_guid": context["products"][sku],
                "quantity_received": quantity,
            },
        )
        assert response.status_code == 201, response.text
    return grn


async def _finalize_grn(client: AsyncClient, context, grn_guid: str) -> dict:
    response = await client.post(
        f"/api/nwms/grns/{grn_guid}/finalize", headers=context["headers"]
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _match_status_by_sku(
    db_session: AsyncSession, context, grn_guid: str
) -> dict[str, GrnItem]:
    result = await db_session.execute(
        select(GrnItem).where(GrnItem.grn_guid == uuid.UUID(grn_guid))
    )
    by_product = {str(item.product_guid): item for item in result.scalars()}
    return {
        sku: by_product[guid]
        for sku, guid in context["products"].items()
        if guid in by_product
    }


@pytest.mark.asyncio
async def test_one_finalize_produces_all_three_outcomes(
    client: AsyncClient, db_session: AsyncSession, context
):
    """§9's definition of done, in Postgres.

    SKU-A arrives at exactly the ordered quantity, SKU-B arrives *over* what was
    outstanding (a genuine variance, not a partial delivery), and SKU-C was never
    on the PO. A and B get stock; C does not.
    """
    po = await _po_with_lines(client, context, {"SKU-A": 100, "SKU-B": 50})
    grn = await _grn_with_lines(
        client, context, {"SKU-A": 100, "SKU-B": 60, "SKU-C": 10}, po_guid=po["guid"]
    )

    await _finalize_grn(client, context, grn["guid"])

    items = await _match_status_by_sku(db_session, context, grn["guid"])
    assert items["SKU-A"].match_status == "matched"
    assert items["SKU-B"].match_status == "quantity_variance"
    assert items["SKU-C"].match_status == "receiving_exception"

    # The two eligible lines carry a PO-line link; the exception has nothing to link to.
    assert items["SKU-A"].matched_po_item_guid is not None
    assert items["SKU-B"].matched_po_item_guid is not None
    assert items["SKU-C"].matched_po_item_guid is None

    # Only the two eligible lines produced stock and work.
    inventory = list((await db_session.execute(select(Inventory))).scalars())
    tasks = list((await db_session.execute(select(PutawayTask))).scalars())
    assert len(inventory) == 2
    assert len(tasks) == 2

    stocked_products = {str(row.product_guid) for row in inventory}
    assert context["products"]["SKU-C"] not in stocked_products
    assert stocked_products == {
        context["products"]["SKU-A"],
        context["products"]["SKU-B"],
    }
    assert sorted(row.quantity_on_hand for row in inventory) == [60, 100]


@pytest.mark.asyncio
async def test_quantity_received_accumulates_onto_po_items(
    client: AsyncClient, db_session: AsyncSession, context
):
    po = await _po_with_lines(client, context, {"SKU-A": 100, "SKU-B": 50})
    grn = await _grn_with_lines(
        client, context, {"SKU-A": 100, "SKU-B": 30, "SKU-C": 10}, po_guid=po["guid"]
    )
    await _finalize_grn(client, context, grn["guid"])

    result = await db_session.execute(
        select(PurchaseOrderItem).where(
            PurchaseOrderItem.po_guid == uuid.UUID(po["guid"])
        )
    )
    received = {
        str(item.product_guid): item.quantity_received for item in result.scalars()
    }
    assert received[context["products"]["SKU-A"]] == 100
    assert received[context["products"]["SKU-B"]] == 30
    # SKU-C was never a PO line, so nothing was accumulated anywhere for it.
    assert context["products"]["SKU-C"] not in received


@pytest.mark.asyncio
async def test_po_status_transitions_across_a_two_delivery_receipt(
    client: AsyncClient, db_session: AsyncSession, context
):
    """One open PO delivered in two shipments — §3.13's own worked example."""
    po = await _po_with_lines(client, context, {"SKU-A": 100, "SKU-B": 50})

    async def po_status() -> str:
        row = await db_session.execute(
            select(PurchaseOrder).where(PurchaseOrder.guid == uuid.UUID(po["guid"]))
        )
        found = row.scalar_one()
        await db_session.refresh(found)
        return found.status

    assert await po_status() == "open"

    # Delivery 1: part of SKU-A only. Some received, not all.
    first = await _grn_with_lines(client, context, {"SKU-A": 40}, po_guid=po["guid"])
    await _finalize_grn(client, context, first["guid"])
    assert await po_status() == "partially_received"

    # Delivery 2: the outstanding 60 of SKU-A plus all of SKU-B. Now complete.
    second = await _grn_with_lines(
        client, context, {"SKU-A": 60, "SKU-B": 50}, po_guid=po["guid"]
    )
    await _finalize_grn(client, context, second["guid"])
    assert await po_status() == "closed"

    # Both deliveries matched: a partial receipt against an open PO is normal
    # mid-fulfillment behavior, not a variance — only receiving *more* than what
    # is actually outstanding would be. The first delivery's 40-of-100 doesn't
    # exceed anything outstanding, so it matched same as the closing delivery.
    first_items = await _match_status_by_sku(db_session, context, first["guid"])
    second_items = await _match_status_by_sku(db_session, context, second["guid"])
    assert first_items["SKU-A"].match_status == "matched"
    assert second_items["SKU-A"].match_status == "matched"
    assert second_items["SKU-B"].match_status == "matched"

    result = await db_session.execute(
        select(PurchaseOrderItem).where(
            PurchaseOrderItem.po_guid == uuid.UUID(po["guid"])
        )
    )
    received = {
        str(item.product_guid): item.quantity_received for item in result.scalars()
    }
    assert received[context["products"]["SKU-A"]] == 100
    assert received[context["products"]["SKU-B"]] == 50


@pytest.mark.asyncio
async def test_grn_without_a_po_is_completely_unchanged(
    client: AsyncClient, db_session: AsyncSession, context, fake_datahub
):
    """An off-PO/ad-hoc receipt skips matching entirely (PRD §3.13's fallback)."""
    grn = await _grn_with_lines(client, context, {"SKU-A": 10, "SKU-C": 5})
    finalized = await _finalize_grn(client, context, grn["guid"])
    assert finalized["po_guid"] is None

    items = await _match_status_by_sku(db_session, context, grn["guid"])
    assert items["SKU-A"].match_status is None
    assert items["SKU-C"].match_status is None
    assert items["SKU-A"].matched_po_item_guid is None

    # Every line produced stock — nothing was gated.
    inventory = list((await db_session.execute(select(Inventory))).scalars())
    tasks = list((await db_session.execute(select(PutawayTask))).scalars())
    assert len(inventory) == 2
    assert len(tasks) == 2

    # And nothing was published: there is no match to report.
    assert fake_datahub.upserted == []
    assert fake_datahub.mcps == []


@pytest.mark.asyncio
async def test_match_writes_tags_for_variance_and_exception_only(
    client: AsyncClient, context, fake_datahub
):
    """A clean match gets no tag — only the two outcomes worth a human's attention."""
    po = await _po_with_lines(client, context, {"SKU-A": 100, "SKU-B": 50})
    grn = await _grn_with_lines(
        client, context, {"SKU-A": 100, "SKU-B": 60, "SKU-C": 10}, po_guid=po["guid"]
    )
    await _finalize_grn(client, context, grn["guid"])

    datasets = fake_datahub.upserted_of_type("Dataset")
    tagged: dict[str, set[str]] = {}
    for dataset in datasets:
        sku = next(s for s in context["products"] if s in str(dataset.urn))
        tagged[sku] = {
            str(assoc.tag).split(":")[-1] for assoc in (dataset.tags or [])
        }

    # SKU-A matched cleanly, so nothing was written for it at all.
    assert "SKU-A" not in tagged
    assert tagged["SKU-B"] == {"po-quantity-variance"}
    assert tagged["SKU-C"] == {"po-receiving-exception"}


@pytest.mark.asyncio
async def test_match_writes_lineage_with_a_non_zero_audit_stamp(
    client: AsyncClient, context, fake_datahub
):
    """§9 step 5 — the edge must carry a real timestamp.

    `client.lineage.add_lineage()` always writes auditStamp.time=0, which this
    project has had to fix twice. Asserting non-zero here is what stops a third.
    """
    po = await _po_with_lines(client, context, {"SKU-A": 100, "SKU-B": 50})
    grn = await _grn_with_lines(
        client, context, {"SKU-A": 100, "SKU-B": 60, "SKU-C": 10}, po_guid=po["guid"]
    )
    await _finalize_grn(client, context, grn["guid"])

    # The convenience wrapper must not have been used.
    assert fake_datahub.lineage_calls == []

    lineage_mcps = [
        mcp
        for mcp in fake_datahub.mcps
        if type(mcp.aspect).__name__ == "UpstreamLineageClass"
    ]
    # One edge per eligible line; the exception has no PO line to point at.
    assert len(lineage_mcps) == 2

    for mcp in lineage_mcps:
        assert "app_nwms_grn_item." in str(mcp.entityUrn)
        upstreams = mcp.aspect.upstreams
        assert len(upstreams) == 1
        assert "app_nwms_purchase_order_item." in str(upstreams[0].dataset)
        assert upstreams[0].auditStamp.time > 0
        assert "procurement-matching" in str(upstreams[0].auditStamp.actor)


@pytest.mark.asyncio
async def test_datahub_outage_does_not_fail_a_committed_receipt(
    client: AsyncClient, db_session: AsyncSession, context, monkeypatch
):
    """Goods on the floor are not un-received by a catalog outage."""
    from tests.fake_datahub import ExplodingDataHubClient

    monkeypatch.setattr(
        "app.services.datahub_procurement_publisher.build_client",
        lambda: ExplodingDataHubClient(),
    )

    po = await _po_with_lines(client, context, {"SKU-A": 100})
    grn = await _grn_with_lines(client, context, {"SKU-A": 100}, po_guid=po["guid"])

    finalized = await _finalize_grn(client, context, grn["guid"])
    assert finalized["doc_status"] == "FINAL"

    items = await _match_status_by_sku(db_session, context, grn["guid"])
    assert items["SKU-A"].match_status == "matched"
    assert len(list((await db_session.execute(select(Inventory))).scalars())) == 1


@pytest.mark.asyncio
async def test_existing_tags_and_owners_survive_a_variance_write(
    client: AsyncClient, context, fake_datahub
):
    """The Log-6 clobbering bug, guarded on this write path too.

    Market Trend Analyst and Warehouse Optimization own the same per-SKU entity.
    Reconstructing it with only this writer's owner would silently erase theirs.
    """
    from datahub.metadata.schema_classes import (
        DomainsClass,
        GlobalTagsClass,
        OwnershipClass,
        OwnerClass,
        TagAssociationClass,
    )

    from app.agents.datahub_client import sku_dataset_urn

    sku_urn = str(sku_dataset_urn(context["tenant_guid"], "SKU-B"))
    fake_datahub._graph.tags_responses[sku_urn] = GlobalTagsClass(
        tags=[TagAssociationClass(tag="urn:li:tag:trending-up")]
    )
    fake_datahub._graph.aspect_responses[(sku_urn, OwnershipClass)] = OwnershipClass(
        owners=[
            OwnerClass(
                owner="urn:li:corpuser:ant-wms-market-trend-analyst",
                type="CUSTOM",
                typeUrn="urn:li:ownershipType:ant-wms-ai-agent",
            )
        ]
    )
    fake_datahub._graph.aspect_responses[(sku_urn, DomainsClass)] = DomainsClass(
        domains=["urn:li:domain:ant-wms-demand-forecasting"]
    )

    po = await _po_with_lines(client, context, {"SKU-B": 50})
    grn = await _grn_with_lines(client, context, {"SKU-B": 60}, po_guid=po["guid"])
    await _finalize_grn(client, context, grn["guid"])

    dataset = next(
        d for d in fake_datahub.upserted_of_type("Dataset") if "SKU-B" in str(d.urn)
    )

    tags = {str(assoc.tag).split(":")[-1] for assoc in dataset.tags}
    assert tags == {"trending-up", "po-quantity-variance"}

    owners = {str(owner.owner) for owner in dataset.owners}
    assert "urn:li:corpuser:ant-wms-market-trend-analyst" in owners
    assert "urn:li:corpuser:ant-wms-procurement-matching" in owners

    # An existing domain wins over this writer's Procurement default.
    assert "demand-forecasting" in str(dataset.domain)


@pytest.mark.asyncio
async def test_procurement_owner_is_not_an_ai_agent_type(
    client: AsyncClient, context, fake_datahub
):
    """§1.5's distinction: no LLM ran, so the AI Agent ownership type must not appear."""
    po = await _po_with_lines(client, context, {"SKU-B": 50})
    grn = await _grn_with_lines(client, context, {"SKU-B": 60}, po_guid=po["guid"])
    await _finalize_grn(client, context, grn["guid"])

    dataset = next(
        d for d in fake_datahub.upserted_of_type("Dataset") if "SKU-B" in str(d.urn)
    )
    procurement_owner = next(
        owner
        for owner in dataset.owners
        if "procurement-matching" in str(owner.owner)
    )
    owner_type = str(procurement_owner.typeUrn or procurement_owner.type)
    assert "ai-agent" not in owner_type
    assert "TECHNICAL_OWNER" in owner_type


@pytest.mark.asyncio
async def test_finalize_conflicts_when_the_linked_po_belongs_to_another_tenant(
    client: AsyncClient, db_session: AsyncSession, context
):
    """A cross-tenant PO link must be loud, not a silent unmatched receipt."""
    other = await client.post("/auth/setup-test-tenant")
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    other_warehouse = await client.post(
        "/api/nwms/warehouses", headers=other_headers, json={"name": "Other WH"}
    )
    other_supplier = await client.post(
        "/api/nwms/entities",
        headers=other_headers,
        json={"entity_type": "SUPPLIER", "name": "Other Supplier"},
    )
    foreign_po = (
        await client.post(
            "/api/nwms/purchase-orders",
            headers=other_headers,
            json={
                "supplier_entity_guid": other_supplier.json()["guid"],
                "warehouse_guid": other_warehouse.json()["guid"],
            },
        )
    ).json()

    grn = await _grn_with_lines(
        client, context, {"SKU-A": 10}, po_guid=foreign_po["guid"]
    )
    response = await client.post(
        f"/api/nwms/grns/{grn['guid']}/finalize", headers=context["headers"]
    )
    assert response.status_code == 409

    # Nothing was half-applied: no stock, and the GRN is still a Draft.
    assert list((await db_session.execute(select(Inventory))).scalars()) == []
    still_draft = await client.get(
        f"/api/nwms/grns/{grn['guid']}", headers=context["headers"]
    )
    assert still_draft.json()["doc_status"] == "DRAFT"


@pytest.mark.asyncio
async def test_partial_receipt_matches_only_true_over_receipt_is_a_variance(
    client: AsyncClient, db_session: AsyncSession, context
):
    """The bug this guards against: a partial delivery is not an anomaly.

    First delivery takes 40 of 100 — a normal partial receipt, matched. A second,
    separate PO line for SKU-B is over-delivered in one shot — a real anomaly,
    variance. Both cases share one finalize so the distinction is per-line, not
    per-GRN.
    """
    po = await _po_with_lines(client, context, {"SKU-A": 100, "SKU-B": 50})
    grn = await _grn_with_lines(
        client, context, {"SKU-A": 40, "SKU-B": 55}, po_guid=po["guid"]
    )
    await _finalize_grn(client, context, grn["guid"])

    items = await _match_status_by_sku(db_session, context, grn["guid"])
    assert items["SKU-A"].match_status == "matched"
    assert items["SKU-B"].match_status == "quantity_variance"
