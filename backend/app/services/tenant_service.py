import uuid
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tenant import Tenant
from app.schemas.tenant import TenantCreate

class DuplicateTenantError(Exception):
    """Raised when tenant name conflicts with an existing tenant name."""
    pass

class TenantService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, tenant_id: uuid.UUID) -> Tenant | None:
        return await self.db.get(Tenant, tenant_id)

    async def get_by_name(self, name: str) -> Tenant | None:
        result = await self.db.execute(select(Tenant).where(Tenant.name == name))
        return result.scalar_one_or_none()

    async def create(self, payload: TenantCreate) -> Tenant:
        tenant = Tenant(name=payload.name)
        self.db.add(tenant)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateTenantError("Tenant with this name already exists") from exc
        await self.db.refresh(tenant)
        return tenant

    async def list_tenants(self, skip: int = 0, limit: int = 100) -> tuple[list[Tenant], int]:
        total_result = await self.db.execute(select(func.count(Tenant.id)))
        total = total_result.scalar_one()
        result = await self.db.execute(
            select(Tenant).order_by(Tenant.created_at).offset(skip).limit(limit)
        )
        return list(result.scalars()), total
