import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_putaway_task_model import PutawayTask


@pytest_asyncio.fixture
async def context(client: AsyncClient, db_session: AsyncSession):
    """Builds a tenant with a warehouse, a supplier entity and one product."""
    setup = await client.post("/auth/setup-test-tenant")
    assert setup.status_code == 201
    body = setup.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    tenant_guid = uuid.UUID(body["tenant"]["guid"])

    warehouse = await client.post(
        "/api/nwms/warehouses",
        headers=headers,
        json={"name": "Main WH", "address": "1 Depot Way"},
    )
    warehouse_guid = warehouse.json()["guid"]

    supplier = await client.post(
        "/api/nwms/entities",
        headers=headers,
        json={"entity_type": "SUPPLIER", "name": "Acme Packaging"},
    )
    assert supplier.status_code == 201
    supplier_guid = supplier.json()["guid"]

    widget = Product(tenant_guid=tenant_guid, sku="SKU-WIDGET", name="Blue Widget")
    db_session.add(widget)
    await db_session.commit()
    await db_session.refresh(widget)

    return {
        "headers": headers,
        "tenant_guid": tenant_guid,
        "warehouse_guid": warehouse_guid,
        "supplier_guid": supplier_guid,
        "widget_guid": str(widget.guid),
    }


async def _create_po(client: AsyncClient, context) -> dict:
    response = await client.post(
        "/api/nwms/purchase-orders",
        headers=context["headers"],
        json={
            "supplier_entity_guid": context["supplier_guid"],
            "warehouse_guid": context["warehouse_guid"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _add_item(client: AsyncClient, context, po_guid: str, **overrides):
    payload = {
        "po_guid": po_guid,
        "product_guid": context["widget_guid"],
        "quantity_ordered": 100,
    }
    payload.update(overrides)
    return await client.post(
        "/api/nwms/purchase-order-items", headers=context["headers"], json=payload
    )


@pytest.mark.asyncio
async def test_po_number_is_server_generated_and_increments_per_tenant(
    client: AsyncClient, context
):
    """Numbering starts at PO-10000 and climbs; a client-sent number is ignored."""
    first = await _create_po(client, context)
    assert first["po_number"] == "PO-10000"
    assert first["doc_status"] == "DRAFT"
    assert first["status"] == "open"

    second = await _create_po(client, context)
    assert second["po_number"] == "PO-10001"

    ignored = await client.post(
        "/api/nwms/purchase-orders",
        headers=context["headers"],
        json={
            "supplier_entity_guid": context["supplier_guid"],
            "warehouse_guid": context["warehouse_guid"],
            "po_number": "PO-99999",
        },
    )
    assert ignored.status_code == 201
    assert ignored.json()["po_number"] == "PO-10002"


@pytest.mark.asyncio
async def test_numbering_restarts_per_tenant(client: AsyncClient, context):
    """A fresh tenant's first PO is 10000 even though another tenant has some."""
    await _create_po(client, context)

    other = await client.post("/auth/setup-test-tenant")
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    other_warehouse = await client.post(
        "/api/nwms/warehouses",
        headers=other_headers,
        json={"name": "Other WH", "address": "9 Depot Way"},
    )
    other_supplier = await client.post(
        "/api/nwms/entities",
        headers=other_headers,
        json={"entity_type": "SUPPLIER", "name": "Bolt & Bracket Co"},
    )
    response = await client.post(
        "/api/nwms/purchase-orders",
        headers=other_headers,
        json={
            "supplier_entity_guid": other_supplier.json()["guid"],
            "warehouse_guid": other_warehouse.json()["guid"],
        },
    )
    assert response.json()["po_number"] == "PO-10000"


@pytest.mark.asyncio
async def test_finalize_locks_the_doc_and_creates_no_downstream_rows(
    client: AsyncClient, db_session: AsyncSession, context
):
    """The defining difference from a GRN finalize: a PO is an expectation.

    Finalizing it must not manufacture stock or putaway work — those only appear
    when goods physically arrive against a linked GRN.
    """
    po = await _create_po(client, context)
    assert (await _add_item(client, context, po["guid"])).status_code == 201

    response = await client.post(
        f"/api/nwms/purchase-orders/{po['guid']}/finalize", headers=context["headers"]
    )
    assert response.status_code == 200, response.text
    assert response.json()["doc_status"] == "FINAL"
    # Nothing has been received yet, so the PO is still open.
    assert response.json()["status"] == "open"

    assert list((await db_session.execute(select(Inventory))).scalars()) == []
    assert list((await db_session.execute(select(PutawayTask))).scalars()) == []

    # Finalizing twice is a conflict.
    again = await client.post(
        f"/api/nwms/purchase-orders/{po['guid']}/finalize", headers=context["headers"]
    )
    assert again.status_code == 409


@pytest.mark.asyncio
async def test_finalized_po_rejects_edits_deletes_and_new_lines(
    client: AsyncClient, context
):
    po = await _create_po(client, context)
    item = (await _add_item(client, context, po["guid"])).json()
    await client.post(
        f"/api/nwms/purchase-orders/{po['guid']}/finalize", headers=context["headers"]
    )

    patch = await client.patch(
        f"/api/nwms/purchase-orders/{po['guid']}",
        headers=context["headers"],
        json={"warehouse_guid": context["warehouse_guid"]},
    )
    assert patch.status_code == 409

    delete = await client.delete(
        f"/api/nwms/purchase-orders/{po['guid']}", headers=context["headers"]
    )
    assert delete.status_code == 409

    new_line = await _add_item(client, context, po["guid"])
    assert new_line.status_code == 409

    edit_line = await client.patch(
        f"/api/nwms/purchase-order-items/{item['guid']}",
        headers=context["headers"],
        json={"quantity_ordered": 50},
    )
    assert edit_line.status_code == 409

    delete_line = await client.delete(
        f"/api/nwms/purchase-order-items/{item['guid']}", headers=context["headers"]
    )
    assert delete_line.status_code == 409


@pytest.mark.asyncio
async def test_draft_po_is_still_fully_editable(client: AsyncClient, context):
    po = await _create_po(client, context)
    item = (await _add_item(client, context, po["guid"])).json()
    assert item["quantity_received"] == 0

    edit_line = await client.patch(
        f"/api/nwms/purchase-order-items/{item['guid']}",
        headers=context["headers"],
        json={"quantity_ordered": 250},
    )
    assert edit_line.status_code == 200
    assert edit_line.json()["quantity_ordered"] == 250

    delete_line = await client.delete(
        f"/api/nwms/purchase-order-items/{item['guid']}", headers=context["headers"]
    )
    assert delete_line.status_code == 204

    delete_po = await client.delete(
        f"/api/nwms/purchase-orders/{po['guid']}", headers=context["headers"]
    )
    assert delete_po.status_code == 204


@pytest.mark.asyncio
async def test_finalize_404s_for_an_unknown_po(client: AsyncClient, context):
    response = await client.post(
        f"/api/nwms/purchase-orders/{uuid.uuid4()}/finalize", headers=context["headers"]
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_list_filters_and_reports_line_item_counts(client: AsyncClient, context):
    first = await _create_po(client, context)
    await _add_item(client, context, first["guid"])
    await _add_item(client, context, first["guid"])
    second = await _create_po(client, context)
    await client.post(
        f"/api/nwms/purchase-orders/{second['guid']}/finalize", headers=context["headers"]
    )

    listed = await client.get("/api/nwms/purchase-orders", headers=context["headers"])
    assert listed.status_code == 200
    by_guid = {po["guid"]: po for po in listed.json()}
    assert by_guid[first["guid"]]["item_count"] == 2
    assert by_guid[second["guid"]]["item_count"] == 0

    drafts = await client.get(
        "/api/nwms/purchase-orders", headers=context["headers"], params={"doc_status": "DRAFT"}
    )
    assert [po["guid"] for po in drafts.json()] == [first["guid"]]

    by_supplier = await client.get(
        "/api/nwms/purchase-orders",
        headers=context["headers"],
        params={"supplier_entity_guid": context["supplier_guid"]},
    )
    assert len(by_supplier.json()) == 2

    searched = await client.get(
        "/api/nwms/purchase-orders", headers=context["headers"], params={"search": "10000"}
    )
    assert [po["po_number"] for po in searched.json()] == ["PO-10000"]

    single = await client.get(
        f"/api/nwms/purchase-orders/{first['guid']}", headers=context["headers"]
    )
    assert single.json()["item_count"] == 2


@pytest.mark.asyncio
async def test_item_list_filters_by_po_and_resolves_product_fields(
    client: AsyncClient, context
):
    po = await _create_po(client, context)
    other_po = await _create_po(client, context)
    await _add_item(client, context, po["guid"])
    await _add_item(client, context, other_po["guid"])

    scoped = await client.get(
        "/api/nwms/purchase-order-items",
        headers=context["headers"],
        params={"po_guid": po["guid"]},
    )
    assert scoped.status_code == 200
    rows = scoped.json()
    assert len(rows) == 1
    assert rows[0]["product_sku"] == "SKU-WIDGET"
    assert rows[0]["product_name"] == "Blue Widget"

    unscoped = await client.get(
        "/api/nwms/purchase-order-items", headers=context["headers"]
    )
    assert len(unscoped.json()) == 2


@pytest.mark.asyncio
async def test_purchase_orders_are_tenant_scoped(client: AsyncClient, context):
    po = await _create_po(client, context)

    other = await client.post("/auth/setup-test-tenant")
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}

    assert (await client.get("/api/nwms/purchase-orders", headers=other_headers)).json() == []
    cross = await client.get(
        f"/api/nwms/purchase-orders/{po['guid']}", headers=other_headers
    )
    assert cross.status_code == 404
