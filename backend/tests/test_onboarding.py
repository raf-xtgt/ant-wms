import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.user import User
from app.models.tenant import Tenant
from app.models.user_tenant_link import UserTenantLink

@pytest.mark.asyncio
async def test_setup_test_tenant_endpoint(client: AsyncClient, db_session: AsyncSession):
    """Verifies that the /auth/setup-test-tenant endpoint automatically creates a user, tenant, and link, and returns a JWT."""
    response = await client.post("/auth/setup-test-tenant")
    assert response.status_code == 201

    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    
    # Check user response details
    user_data = data["user"]
    assert "guid" in user_data
    assert user_data["email"].startswith("judge_")
    assert user_data["email"].endswith("@antwms.com")
    assert user_data["status"] == "active"

    # Check tenant response details
    tenant_data = data["tenant"]
    assert "guid" in tenant_data
    assert tenant_data["code"].startswith("tenant_")
    assert tenant_data["status"] == "active"

    # Verify database state
    # 1. User exists in database
    result = await db_session.execute(select(User).where(User.email == user_data["email"]))
    db_user = result.scalar_one_or_none()
    assert db_user is not None
    assert str(db_user.guid) == user_data["guid"]

    # 2. Tenant exists in database
    result = await db_session.execute(select(Tenant).where(Tenant.code == tenant_data["code"]))
    db_tenant = result.scalar_one_or_none()
    assert db_tenant is not None
    assert str(db_tenant.guid) == tenant_data["guid"]

    # 3. User tenant link exists in database as owner
    result = await db_session.execute(
        select(UserTenantLink).where(
            UserTenantLink.user_guid == db_user.guid,
            UserTenantLink.tenant_guid == db_tenant.guid
        )
    )
    db_link = result.scalar_one_or_none()
    assert db_link is not None
    assert db_link.role == "owner"
    assert db_link.status == "active"
