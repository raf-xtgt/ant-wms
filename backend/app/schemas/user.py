import uuid
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field, model_validator


class UserBase(BaseModel):
    email: EmailStr
    phone: str | None = Field(default=None, max_length=50)


class UserCreate(UserBase):
    """Registration payload — creates user and links to a tenant with a role."""

    password: str = Field(..., min_length=8, description="User password (min 8 characters)")
    password_confirm: str = Field(..., min_length=8)
    tenant_guid: uuid.UUID = Field(..., description="Tenant to join on registration")
    role: str = Field(default="viewer", description="Role within the tenant (owner, manager, picker, viewer)")

    @model_validator(mode="after")
    def passwords_match(self) -> "UserCreate":
        if self.password != self.password_confirm:
            raise ValueError("Passwords do not match")
        return self


class UserResponse(UserBase):
    guid: uuid.UUID
    status: str
    created_date: datetime

    model_config = {"from_attributes": True}


class UserWithTenantResponse(UserResponse):
    """User response enriched with the active tenant context."""

    active_tenant_guid: uuid.UUID | None = None
    active_role: str | None = None


from app.schemas.tenant import TenantResponse


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TokenPayload(BaseModel):
    """Internal representation of JWT claims."""

    sub: str  # user guid
    tenant_guid: str  # active tenant guid
    role: str  # role within active tenant


class SetupTestTenantResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
    tenant: TenantResponse

