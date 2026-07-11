import uuid
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field, model_validator

class UserBase(BaseModel):
    email: EmailStr
    username: str = Field(..., min_length=3, max_length=50)

class UserCreate(UserBase):
    password: str = Field(..., min_length=8, description="User password (min 8 characters)")
    password_confirm: str = Field(..., min_length=8)
    tenant_id: uuid.UUID = Field(..., description="ID of the tenant this user belongs to")
    role: str = Field(default="operator", description="Role of the user (e.g. admin, operator, viewer)")

    @model_validator(mode="after")
    def passwords_match(self) -> "UserCreate":
        if self.password != self.password_confirm:
            raise ValueError("Passwords do not match")
        return self

class UserResponse(UserBase):
    id: int
    role: str
    tenant_id: uuid.UUID
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}

class UserListResponse(BaseModel):
    total: int
    items: list[UserResponse]

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
