import uuid

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tenant import Tenant
from app.schemas.tenant import TenantCreate, TenantUpdate


class DuplicateTenantError(Exception):
    """Raised when tenant code conflicts with an existing tenant."""
    pass


class TenantService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, tenant_guid: uuid.UUID) -> Tenant | None:
        return await self.db.get(Tenant, tenant_guid)

    async def get_by_code(self, code: str) -> Tenant | None:
        result = await self.db.execute(select(Tenant).where(Tenant.code == code))
        return result.scalar_one_or_none()

    async def create(self, payload: TenantCreate) -> Tenant:
        tenant = Tenant(
            code=payload.code,
            name=payload.name,
            domain_name=payload.domain_name,
            status="active",
        )
        self.db.add(tenant)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateTenantError(
                f"Tenant with code '{payload.code}' already exists"
            ) from exc
        await self.db.refresh(tenant)
        return tenant

    async def update(self, tenant_guid: uuid.UUID, payload: TenantUpdate) -> Tenant | None:
        tenant = await self.get_by_guid(tenant_guid)
        if tenant is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(tenant, field, value)

        await self.db.commit()
        await self.db.refresh(tenant)
        return tenant

    async def list_tenants(
        self, skip: int = 0, limit: int = 100, status: str | None = None
    ) -> tuple[list[Tenant], int]:
        """Lists tenants with optional status filter."""
        query = select(Tenant)
        count_query = select(func.count(Tenant.guid))

        if status:
            query = query.where(Tenant.status == status)
            count_query = count_query.where(Tenant.status == status)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(Tenant.created_date).offset(skip).limit(limit)
        )
        return list(result.scalars()), total
