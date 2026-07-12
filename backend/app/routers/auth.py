import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Depends, status, Header
from fastapi.security import OAuth2PasswordRequestForm

from app.dependencies import DbDep, ActiveUserDep
from app.schemas.user import UserCreate, UserResponse, UserWithTenantResponse, TokenResponse, SetupTestTenantResponse
from app.schemas.user_tenant_link import MembershipResponse
from app.services.user_service import UserService, DuplicateUserError

router = APIRouter()


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register_user(payload: UserCreate, db: DbDep):
    """Registers a new user and links them to the specified tenant with a role."""
    service = UserService(db)
    try:
        user, _link = await service.create(payload)
        return user
    except DuplicateUserError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.post("/setup-test-tenant", response_model=SetupTestTenantResponse, status_code=status.HTTP_201_CREATED)
async def setup_test_tenant(db: DbDep):
    """Frictionless onboarding: automatically sets up a test tenant and user, linking them as owner."""
    service = UserService(db)
    return await service.setup_test_tenant()


@router.post("/token", response_model=TokenResponse)
async def login(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: DbDep,
    x_tenant_guid: uuid.UUID = Header(..., description="Tenant context for authentication"),
):
    """Authenticates user credentials scoped to a specific tenant.

    Requires X-Tenant-Guid header to specify which tenant context to authenticate into.
    Returns a JWT embedding the tenant_guid and the user's role within that tenant.
    """
    service = UserService(db)
    token = await service.authenticate(
        email=form_data.username,
        password=form_data.password,
        tenant_guid=x_tenant_guid,
    )
    if token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials or no active membership in the specified tenant",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return {"access_token": token, "token_type": "bearer"}


@router.get("/me", response_model=UserWithTenantResponse)
async def get_current_user_profile(current_user: ActiveUserDep):
    """Retrieves the profile of the currently authenticated user with active tenant context."""
    return current_user


@router.get("/me/tenants", response_model=list[MembershipResponse])
async def get_my_tenants(current_user: ActiveUserDep, db: DbDep):
    """Lists all tenant memberships for the authenticated user."""
    service = UserService(db)
    links = await service.get_user_memberships(current_user.guid)
    return [
        MembershipResponse(
            tenant_guid=link.tenant.guid,
            tenant_code=link.tenant.code,
            tenant_name=link.tenant.name,
            role=link.role,
            status=link.status,
        )
        for link in links
    ]
