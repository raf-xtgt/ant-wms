import uuid
from typing import Annotated, AsyncGenerator

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency for acquiring database sessions with automated transaction rollback on failures."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


# Database connection dependency injection alias
DbDep = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: DbDep,
) -> User:
    """Authentication dependency returning the user parsed from the JWT.

    The JWT contains: sub (user guid), tenant_guid, role.
    We attach _active_tenant_guid and _active_role to the user instance
    so downstream dependencies can access the tenant context without re-decoding.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.algorithm],
        )
        subject = payload.get("sub")
        tenant_guid_str = payload.get("tenant_guid")
        role = payload.get("role")
        if subject is None or tenant_guid_str is None:
            raise credentials_exception
        user_guid = uuid.UUID(subject)
        tenant_guid = uuid.UUID(tenant_guid_str)
    except (JWTError, TypeError, ValueError):
        raise credentials_exception

    user = await db.get(User, user_guid)
    if user is None:
        raise credentials_exception

    # Attach JWT-derived tenant context as transient attributes
    user._active_tenant_guid = tenant_guid  # type: ignore[attr-defined]
    user._active_role = role  # type: ignore[attr-defined]
    return user


async def get_current_active_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Verifies that the authenticated user is currently active in the system."""
    if current_user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account",
        )
    return current_user


# Active user dependency alias
ActiveUserDep = Annotated[User, Depends(get_current_active_user)]


def get_tenant_context(
    current_user: ActiveUserDep,
) -> uuid.UUID:
    """Resolves the current request's tenant context from the JWT claims.

    The tenant_guid is embedded in the token at login time (scoped to a specific
    tenant the user has membership in). This prevents cross-tenant access without
    storing a single tenant FK on the user row.
    """
    tenant_guid = getattr(current_user, "_active_tenant_guid", None)
    if tenant_guid is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No active tenant context in token",
        )
    return tenant_guid


# Tenant dependency injection alias
TenantDep = Annotated[uuid.UUID, Depends(get_tenant_context)]


def get_active_role(
    current_user: ActiveUserDep,
) -> str:
    """Resolves the user's role within the active tenant from JWT claims."""
    role = getattr(current_user, "_active_role", None)
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No role context in token",
        )
    return role


# Role dependency injection alias
RoleDep = Annotated[str, Depends(get_active_role)]
