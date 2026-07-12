import uuid
from datetime import datetime, timedelta, timezone

from jose import jwt
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.tenant import Tenant
from app.models.user import User
from app.models.user_tenant_link import UserTenantLink
from app.schemas.user import UserCreate

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class DuplicateUserError(Exception):
    """Raised when a unique user field conflicts with an existing row."""
    pass


class MembershipNotFoundError(Exception):
    """Raised when user has no active membership in the requested tenant."""
    pass


class UserService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, user_guid: uuid.UUID) -> User | None:
        return await self.db.get(User, user_guid)

    async def get_by_email(self, email: str) -> User | None:
        result = await self.db.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def get_user_with_links(self, user_guid: uuid.UUID) -> User | None:
        """Fetches user with all tenant_links eagerly loaded."""
        result = await self.db.execute(
            select(User)
            .options(selectinload(User.tenant_links))
            .where(User.guid == user_guid)
        )
        return result.scalar_one_or_none()

    async def create(self, payload: UserCreate) -> tuple[User, UserTenantLink]:
        """Creates a new user and links them to the specified tenant with a role.

        Returns the created user and the membership link.
        """
        user = User(
            email=payload.email,
            phone=payload.phone,
            hashed_password=pwd_context.hash(payload.password),
            status="active",
        )
        self.db.add(user)
        try:
            await self.db.flush()  # Get user.guid assigned
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateUserError("Email already registered") from exc

        # Create tenant membership
        link = UserTenantLink(
            user_guid=user.guid,
            tenant_guid=payload.tenant_guid,
            role=payload.role,
            status="active",
        )
        self.db.add(link)

        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateUserError("Failed to create user membership") from exc

        await self.db.refresh(user)
        await self.db.refresh(link)
        return user, link

    async def get_membership(
        self, user_guid: uuid.UUID, tenant_guid: uuid.UUID
    ) -> UserTenantLink | None:
        """Finds the active membership link between a user and a tenant."""
        result = await self.db.execute(
            select(UserTenantLink).where(
                UserTenantLink.user_guid == user_guid,
                UserTenantLink.tenant_guid == tenant_guid,
                UserTenantLink.status == "active",
            )
        )
        return result.scalar_one_or_none()

    async def get_user_memberships(self, user_guid: uuid.UUID) -> list[UserTenantLink]:
        """Returns all active tenant memberships for a user."""
        result = await self.db.execute(
            select(UserTenantLink)
            .options(selectinload(UserTenantLink.tenant))
            .where(
                UserTenantLink.user_guid == user_guid,
                UserTenantLink.status == "active",
            )
        )
        return list(result.scalars())

    async def authenticate(
        self, email: str, password: str, tenant_guid: uuid.UUID
    ) -> str | None:
        """Verifies credentials and issues a JWT scoped to a specific tenant.

        The token embeds tenant_guid and the user's role within that tenant.
        Returns None if authentication fails.
        """
        user = await self.get_by_email(email)
        if user is None or not pwd_context.verify(password, user.hashed_password):
            return None

        if user.status != "active":
            return None

        # Verify membership in the requested tenant
        membership = await self.get_membership(user.guid, tenant_guid)
        if membership is None:
            return None

        expire = datetime.now(timezone.utc) + timedelta(
            minutes=settings.access_token_expire_minutes
        )
        payload = {
            "sub": str(user.guid),
            "tenant_guid": str(tenant_guid),
            "role": membership.role,
            "exp": expire,
        }
        return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)

    async def add_tenant_membership(
        self, user_guid: uuid.UUID, tenant_guid: uuid.UUID, role: str = "viewer"
    ) -> UserTenantLink:
        """Adds a user to an additional tenant."""
        link = UserTenantLink(
            user_guid=user_guid,
            tenant_guid=tenant_guid,
            role=role,
            status="active",
        )
        self.db.add(link)
        await self.db.commit()
        await self.db.refresh(link)
        return link

    async def setup_test_tenant(self) -> dict:
        """Sets up a test tenant and user, links them, and returns an access token."""
        import random
        import string

        # 1. Generate unique details
        suffix = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
        email = f"judge_{suffix}@antwms.com"
        password = "".join(random.choices(string.ascii_letters + string.digits, k=12))
        tenant_code = f"tenant_{suffix}"
        tenant_name = f"Tenant {suffix}"

        # 2. Create the tenant
        tenant = Tenant(
            code=tenant_code,
            name=tenant_name,
            domain_name="antwms.com",
            status="active"
        )
        self.db.add(tenant)
        await self.db.flush()

        # 3. Create the user
        user = User(
            email=email,
            phone=None,
            hashed_password=pwd_context.hash(password),
            status="active"
        )
        self.db.add(user)
        await self.db.flush()

        # 4. Link user to tenant as owner
        link = UserTenantLink(
            user_guid=user.guid,
            tenant_guid=tenant.guid,
            role="owner",
            status="active"
        )
        self.db.add(link)
        await self.db.commit()

        # Refresh instances
        await self.db.refresh(user)
        await self.db.refresh(tenant)

        # 5. Generate token
        expire = datetime.now(timezone.utc) + timedelta(
            minutes=settings.access_token_expire_minutes
        )
        payload = {
            "sub": str(user.guid),
            "tenant_guid": str(tenant.guid),
            "role": "owner",
            "exp": expire,
        }
        access_token = jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)

        return {
            "access_token": access_token,
            "token_type": "bearer",
            "user": user,
            "tenant": tenant
        }

