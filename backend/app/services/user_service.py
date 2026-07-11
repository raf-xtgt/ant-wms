from datetime import datetime, timedelta, timezone
from jose import jwt
from passlib.context import CryptContext
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.user import User
from app.schemas.user import UserCreate

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

class DuplicateUserError(Exception):
    """Raised when a unique user field conflicts with an existing row."""
    pass

class UserService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_email(self, email: str) -> User | None:
        result = await self.db.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def create(self, payload: UserCreate) -> User:
        user = User(
            email=payload.email,
            username=payload.username,
            hashed_password=pwd_context.hash(payload.password),
            tenant_id=payload.tenant_id,
            role=payload.role
        )
        self.db.add(user)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateUserError("Email already registered under a tenant") from exc
        await self.db.refresh(user)
        return user

    async def list_users(self, tenant_id: str, skip: int = 0, limit: int = 20) -> tuple[list[User], int]:
        """Lists users within a specific tenant context to maintain strict data boundaries."""
        total_result = await self.db.execute(
            select(func.count(User.id)).where(User.tenant_id == tenant_id)
        )
        total = total_result.scalar_one()
        result = await self.db.execute(
            select(User)
            .where(User.tenant_id == tenant_id)
            .order_by(User.id)
            .offset(skip)
            .limit(limit)
        )
        return list(result.scalars()), total

    async def authenticate(self, email: str, password: str) -> str | None:
        """Verifies email and password credentials, returning a JWT token upon successful authentication."""
        user = await self.get_by_email(email)
        if user is None or not pwd_context.verify(password, user.hashed_password):
            return None
        
        expire = datetime.now(timezone.utc) + timedelta(
            minutes=settings.access_token_expire_minutes
        )
        # Dynamic tenant ID claims embedded within the token
        payload = {
            "sub": str(user.id),
            "exp": expire,
            "tenant_id": str(user.tenant_id),
            "role": user.role
        }
        return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)
