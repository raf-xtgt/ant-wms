import uuid

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.schemas.app_nwms_wh_layout_node_schema import WhLayoutNodeCreate, WhLayoutNodeUpdate


class WhLayoutNodeService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> WhLayoutNode | None:
        result = await self.db.execute(
            select(WhLayoutNode).where(WhLayoutNode.guid == guid, WhLayoutNode.tenant_guid == tenant_guid)
        )
        return result.scalar_one_or_none()

    async def list_nodes(
        self, tenant_guid: uuid.UUID, floor_guid: uuid.UUID | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[WhLayoutNode], int]:
        query = select(WhLayoutNode).where(WhLayoutNode.tenant_guid == tenant_guid)
        count_query = select(func.count(WhLayoutNode.guid)).where(WhLayoutNode.tenant_guid == tenant_guid)

        if floor_guid:
            query = query.where(WhLayoutNode.floor_guid == floor_guid)
            count_query = count_query.where(WhLayoutNode.floor_guid == floor_guid)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(WhLayoutNode.created_date).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: WhLayoutNodeCreate, tenant_guid: uuid.UUID) -> WhLayoutNode:
        node = WhLayoutNode(
            tenant_guid=tenant_guid,
            warehouse_guid=payload.warehouse_guid,
            floor_guid=payload.floor_guid,
            category=payload.category,
            type=payload.type,
            name=payload.name,
            x=payload.x,
            y=payload.y,
            w=payload.w,
            h=payload.h,
            row_code=payload.row_code,
            aisle_code=payload.aisle_code,
            shelves_count=payload.shelves_count,
            bins_per_shelf=payload.bins_per_shelf,
        )
        self.db.add(node)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise ValueError("Layout node creation failed due to constraint violation") from exc
        await self.db.refresh(node)
        return node

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: WhLayoutNodeUpdate) -> WhLayoutNode | None:
        node = await self.get_by_guid(guid, tenant_guid)
        if node is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(node, field, value)

        await self.db.commit()
        await self.db.refresh(node)
        return node

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        node = await self.get_by_guid(guid, tenant_guid)
        if node is None:
            return False
        await self.db.delete(node)
        await self.db.commit()
        return True
