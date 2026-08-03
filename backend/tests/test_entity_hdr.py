import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_entity_hdr_model import EntityHdr


async def _onboard(client: AsyncClient) -> tuple[dict[str, str], str]:
    """Bootstraps a tenant + user + token, returning auth headers and tenant guid."""
    res = await client.post("/auth/setup-test-tenant")
    assert res.status_code == 201
    data = res.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["tenant"]["guid"]


@pytest.mark.asyncio
async def test_create_supplier_and_buyer(client: AsyncClient, db_session: AsyncSession):
    headers, tenant_guid = await _onboard(client)

    supplier_res = await client.post(
        "/api/nwms/entities",
        json={
            "entity_type": "SUPPLIER",
            "name": "Acme Packaging",
            "address": "12 Mill Road",
            "phone": "+1-555-0100",
            "email": "orders@acme.example",
        },
        headers=headers,
    )
    assert supplier_res.status_code == 201
    supplier = supplier_res.json()
    assert supplier["entity_type"] == "SUPPLIER"
    assert supplier["name"] == "Acme Packaging"
    assert supplier["phone"] == "+1-555-0100"
    assert supplier["email"] == "orders@acme.example"
    assert supplier["status"] == "active"
    assert supplier["tenant_guid"] == tenant_guid

    # The optional contact fields really are optional.
    buyer_res = await client.post(
        "/api/nwms/entities",
        json={"entity_type": "BUYER", "name": "Northside Retail"},
        headers=headers,
    )
    assert buyer_res.status_code == 201
    buyer = buyer_res.json()
    assert buyer["entity_type"] == "BUYER"
    assert buyer["address"] is None
    assert buyer["phone"] is None
    assert buyer["email"] is None

    result = await db_session.execute(
        select(EntityHdr).where(EntityHdr.tenant_guid == uuid.UUID(tenant_guid))
    )
    assert len(result.scalars().all()) == 2


@pytest.mark.asyncio
async def test_list_filtered_by_entity_type(client: AsyncClient):
    headers, _ = await _onboard(client)

    for entity_type, name in [
        ("SUPPLIER", "Acme Packaging"),
        ("SUPPLIER", "Bolt & Bracket Co"),
        ("BUYER", "Northside Retail"),
    ]:
        res = await client.post(
            "/api/nwms/entities",
            json={"entity_type": entity_type, "name": name},
            headers=headers,
        )
        assert res.status_code == 201

    all_res = await client.get("/api/nwms/entities", headers=headers)
    assert all_res.status_code == 200
    assert len(all_res.json()) == 3

    suppliers_res = await client.get(
        "/api/nwms/entities", params={"entity_type": "SUPPLIER"}, headers=headers
    )
    assert suppliers_res.status_code == 200
    suppliers = suppliers_res.json()
    assert len(suppliers) == 2
    assert {s["name"] for s in suppliers} == {"Acme Packaging", "Bolt & Bracket Co"}

    buyers_res = await client.get(
        "/api/nwms/entities", params={"entity_type": "BUYER"}, headers=headers
    )
    assert buyers_res.status_code == 200
    buyers = buyers_res.json()
    assert len(buyers) == 1
    assert buyers[0]["name"] == "Northside Retail"


@pytest.mark.asyncio
async def test_get_update_and_delete(client: AsyncClient):
    headers, _ = await _onboard(client)

    created = (
        await client.post(
            "/api/nwms/entities",
            json={"entity_type": "SUPPLIER", "name": "Acme Packaging"},
            headers=headers,
        )
    ).json()
    guid = created["guid"]

    get_res = await client.get(f"/api/nwms/entities/{guid}", headers=headers)
    assert get_res.status_code == 200
    assert get_res.json()["name"] == "Acme Packaging"

    patch_res = await client.patch(
        f"/api/nwms/entities/{guid}",
        json={"name": "Acme Packaging Ltd", "email": "ap@acme.example", "status": "inactive"},
        headers=headers,
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["name"] == "Acme Packaging Ltd"
    assert updated["email"] == "ap@acme.example"
    assert updated["status"] == "inactive"
    # Untouched fields survive a partial update.
    assert updated["entity_type"] == "SUPPLIER"

    delete_res = await client.delete(f"/api/nwms/entities/{guid}", headers=headers)
    assert delete_res.status_code == 204

    assert (await client.get(f"/api/nwms/entities/{guid}", headers=headers)).status_code == 404
    assert (await client.delete(f"/api/nwms/entities/{guid}", headers=headers)).status_code == 404
    assert (await client.patch(
        f"/api/nwms/entities/{guid}", json={"name": "Ghost"}, headers=headers
    )).status_code == 404


@pytest.mark.asyncio
async def test_invalid_entity_type_rejected_by_schema(client: AsyncClient):
    """The Pydantic pattern is the first of two gates on entity_type."""
    headers, _ = await _onboard(client)

    create_res = await client.post(
        "/api/nwms/entities",
        json={"entity_type": "CUSTOMER", "name": "Northside Retail"},
        headers=headers,
    )
    assert create_res.status_code == 422

    created = (
        await client.post(
            "/api/nwms/entities",
            json={"entity_type": "BUYER", "name": "Northside Retail"},
            headers=headers,
        )
    ).json()
    patch_res = await client.patch(
        f"/api/nwms/entities/{created['guid']}",
        json={"entity_type": "CUSTOMER"},
        headers=headers,
    )
    assert patch_res.status_code == 422

    # The list filter is constrained by the same pattern, so a bad value is a 422
    # rather than a silently empty result set.
    list_res = await client.get(
        "/api/nwms/entities", params={"entity_type": "CUSTOMER"}, headers=headers
    )
    assert list_res.status_code == 422


@pytest.mark.asyncio
async def test_invalid_entity_type_rejected_by_db_constraint(
    client: AsyncClient, db_session: AsyncSession
):
    """Bypassing the schema layer still hits the CHECK constraint.

    SQLite honours CHECK the same way Postgres does, so this asserts the real
    second gate rather than a test-only approximation of it.
    """
    _headers, tenant_guid = await _onboard(client)

    db_session.add(
        EntityHdr(
            tenant_guid=uuid.UUID(tenant_guid),
            entity_type="CUSTOMER",
            name="Northside Retail",
            status="active",
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_entities_are_tenant_scoped(client: AsyncClient):
    headers_a, _ = await _onboard(client)
    headers_b, _ = await _onboard(client)

    created = (
        await client.post(
            "/api/nwms/entities",
            json={"entity_type": "SUPPLIER", "name": "Acme Packaging"},
            headers=headers_a,
        )
    ).json()

    assert (await client.get("/api/nwms/entities", headers=headers_b)).json() == []
    other_tenant_get = await client.get(
        f"/api/nwms/entities/{created['guid']}", headers=headers_b
    )
    assert other_tenant_get.status_code == 404
