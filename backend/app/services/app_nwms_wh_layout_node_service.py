import uuid

from sqlalchemy import select, func, BigInteger
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.schemas.app_nwms_wh_layout_node_schema import WhLayoutNodeCreate, WhLayoutNodeUpdate, WhLayoutNodeSync



RUNNING_NUMBER_START = 100
LOCATION_RUNNING_NUMBER_START = 1000


class WhLayoutNodeService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _next_running_number(self, tenant_guid: uuid.UUID) -> int:
        """Return the next running_number for this tenant (starts at 100)."""
        result = await self.db.execute(
            select(func.max(func.cast(WhLayoutNode.running_number, BigInteger))).where(
                WhLayoutNode.tenant_guid == tenant_guid,
                WhLayoutNode.running_number.isnot(None),
            )
        )
        current_max = result.scalar_one_or_none()
        if current_max is None:
            return RUNNING_NUMBER_START
        return current_max + 1

    async def _next_location_running_number(self, tenant_guid: uuid.UUID) -> int:
        """Return the next running_number for locations in this tenant (starts at 1000)."""
        result = await self.db.execute(
            select(func.max(func.cast(WhLayoutNodeLocation.running_number, BigInteger))).where(
                WhLayoutNodeLocation.tenant_guid == tenant_guid,
                WhLayoutNodeLocation.running_number.isnot(None),
            )
        )
        current_max = result.scalar_one_or_none()
        if current_max is None:
            return LOCATION_RUNNING_NUMBER_START
        return current_max + 1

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
            query.order_by(WhLayoutNode.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: WhLayoutNodeCreate, tenant_guid: uuid.UUID) -> WhLayoutNode:
        running_number = await self._next_running_number(tenant_guid)
        node = WhLayoutNode(
            tenant_guid=tenant_guid,
            warehouse_guid=payload.warehouse_guid,
            floor_guid=payload.floor_guid,
            running_number=str(running_number),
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

    async def sync_layout_nodes(
        self,
        floor_guid: uuid.UUID,
        warehouse_guid: uuid.UUID,
        tenant_guid: uuid.UUID,
        payload: WhLayoutNodeSync,
    ) -> list[WhLayoutNode]:
        """Bulk synchronizes layout nodes and generates locations for storage categories."""
        # 1. Delete existing layout nodes for this floor (cascades delete to locations)
        stmt = select(WhLayoutNode).where(
            WhLayoutNode.floor_guid == floor_guid,
            WhLayoutNode.tenant_guid == tenant_guid,
        )
        res = await self.db.execute(stmt)
        existing_nodes = res.scalars().all()
        for node in existing_nodes:
            await self.db.delete(node)

        # Process deletions first to prevent unique constraints or foreign key key violation conflicts
        await self.db.flush()

        created_nodes = []
        # 2. Recreate nodes with auto-assigned running_numbers
        next_rn = await self._next_running_number(tenant_guid)
        next_loc_rn = await self._next_location_running_number(tenant_guid)
        for item in payload.nodes:
            running_number = str(next_rn)
            next_rn += 1

            node = WhLayoutNode(
                tenant_guid=tenant_guid,
                warehouse_guid=warehouse_guid,
                floor_guid=floor_guid,
                running_number=running_number,
                category=item.category,
                type=item.type,
                name=item.name,
                x=item.x,
                y=item.y,
                w=item.w,
                h=item.h,
                row_code=item.row_code,
                aisle_code=item.aisle_code,
                shelves_count=item.shelves_count,
                bins_per_shelf=item.bins_per_shelf,
            )
            self.db.add(node)
            await self.db.flush()  # Assign guid

            # 3. Auto-generate slots/locations if it's a storage category
            if item.category == "storage":
                row = item.row_code.strip() if item.row_code else "A"
                aisle = item.aisle_code.strip() if item.aisle_code else "01"
                shelves = max(1, item.shelves_count or 1)
                bins = max(1, item.bins_per_shelf or 1)
                
                for s in range(1, shelves + 1):
                    for b in range(1, bins + 1):
                        loc_running_number = str(next_loc_rn)
                        next_loc_rn += 1
                        location_code = f"{row}-{aisle}-{s:02d}-{b:02d}-{running_number}-{loc_running_number}"
                        location = WhLayoutNodeLocation(
                            tenant_guid=tenant_guid,
                            layout_node_guid=node.guid,
                            location_code=location_code,
                            row_code=row,
                            aisle_code=aisle,
                            shelf_number=s,
                            bin_number=b,
                            qr_code_token=f"qr_{uuid.uuid4().hex[:16]}",
                            node_running_number=running_number,
                            running_number=loc_running_number,
                            status="active",
                        )
                        self.db.add(location)

            created_nodes.append(node)

        await self.db.commit()
        return created_nodes

