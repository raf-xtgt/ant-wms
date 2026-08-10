import uuid

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.schemas.app_nwms_wh_layout_node_location_schema import (
    WhLayoutNodeLocationCreate,
    WhLayoutNodeLocationUpdate,
)


class DuplicateLocationError(Exception):
    pass


class WhLayoutNodeLocationService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    def _apply_display_fields(
        self,
        location: WhLayoutNodeLocation,
        node_type: str,
        warehouse_guid: uuid.UUID,
        floor_guid: uuid.UUID,
    ) -> WhLayoutNodeLocation:
        """Attaches the node type, its verbose label, and its warehouse/floor to a location.

        All are transient attributes read by the response schema's
        from_attributes — the same pattern as PutawayTask.source_label. The
        label mirrors the field layout location_code is built from in
        app_nwms_wh_layout_node_service. warehouse_guid/floor_guid let the
        frontend's preloaded location cache filter client-side instead of
        re-querying per warehouse/floor selection.
        """
        type_label = node_type.replace("_", " ").replace("-", " ").title()
        location.node_type = node_type
        location.warehouse_guid = warehouse_guid
        location.floor_guid = floor_guid
        location.display_label = (
            f"Row {location.row_code} - Aisle {location.aisle_code} - "
            f"Shelf {location.shelf_number:02d} - {type_label} {location.node_running_number} - "
            f"Slot {location.running_number} | {location.location_code}"
        )
        return location

    async def _node_context_for(self, layout_node_guid: uuid.UUID) -> tuple[str, uuid.UUID, uuid.UUID]:
        result = await self.db.execute(
            select(WhLayoutNode.type, WhLayoutNode.warehouse_guid, WhLayoutNode.floor_guid).where(
                WhLayoutNode.guid == layout_node_guid
            )
        )
        return result.one()

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> WhLayoutNodeLocation | None:
        result = await self.db.execute(
            select(WhLayoutNodeLocation, WhLayoutNode.type, WhLayoutNode.warehouse_guid, WhLayoutNode.floor_guid)
            .join(WhLayoutNode, WhLayoutNodeLocation.layout_node_guid == WhLayoutNode.guid)
            .where(
                WhLayoutNodeLocation.guid == guid,
                WhLayoutNodeLocation.tenant_guid == tenant_guid,
            )
        )
        row = result.one_or_none()
        if row is None:
            return None
        return self._apply_display_fields(row[0], row[1], row[2], row[3])

    async def list_locations(
        self,
        tenant_guid: uuid.UUID,
        layout_node_guid: uuid.UUID | None = None,
        warehouse_guid: uuid.UUID | None = None,
        floor_guid: uuid.UUID | None = None,
        search: str | None = None,
        status: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[WhLayoutNodeLocation], int]:
        # The node join is unconditional here because every response carries the
        # node's type, warehouse, and floor. layout_node_guid is a non-null FK,
        # so the inner join can never drop a location. count_query still joins
        # only when filtering.
        query = (
            select(WhLayoutNodeLocation, WhLayoutNode.type, WhLayoutNode.warehouse_guid, WhLayoutNode.floor_guid)
            .join(WhLayoutNode, WhLayoutNodeLocation.layout_node_guid == WhLayoutNode.guid)
            .where(WhLayoutNodeLocation.tenant_guid == tenant_guid)
        )
        count_query = select(func.count(WhLayoutNodeLocation.guid)).where(
            WhLayoutNodeLocation.tenant_guid == tenant_guid
        )

        if layout_node_guid:
            query = query.where(WhLayoutNodeLocation.layout_node_guid == layout_node_guid)
            count_query = count_query.where(WhLayoutNodeLocation.layout_node_guid == layout_node_guid)

        if warehouse_guid or floor_guid:
            count_query = count_query.join(
                WhLayoutNode, WhLayoutNodeLocation.layout_node_guid == WhLayoutNode.guid
            )
            if warehouse_guid:
                query = query.where(WhLayoutNode.warehouse_guid == warehouse_guid)
                count_query = count_query.where(WhLayoutNode.warehouse_guid == warehouse_guid)
            if floor_guid:
                query = query.where(WhLayoutNode.floor_guid == floor_guid)
                count_query = count_query.where(WhLayoutNode.floor_guid == floor_guid)

        if search:
            query = query.where(WhLayoutNodeLocation.location_code.ilike(f"%{search}%"))
            count_query = count_query.where(WhLayoutNodeLocation.location_code.ilike(f"%{search}%"))

        if status:
            query = query.where(WhLayoutNodeLocation.status == status)
            count_query = count_query.where(WhLayoutNodeLocation.status == status)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(WhLayoutNodeLocation.created_date.desc()).offset(skip).limit(limit)
        )

        locations = [
            self._apply_display_fields(location, node_type, wh_guid, fl_guid)
            for location, node_type, wh_guid, fl_guid in result.all()
        ]

        return locations, total

    async def create(self, payload: WhLayoutNodeLocationCreate, tenant_guid: uuid.UUID) -> WhLayoutNodeLocation:
        location = WhLayoutNodeLocation(
            tenant_guid=tenant_guid,
            layout_node_guid=payload.layout_node_guid,
            location_code=payload.location_code,
            row_code=payload.row_code,
            aisle_code=payload.aisle_code,
            shelf_number=payload.shelf_number,
            bin_number=payload.bin_number,
            qr_code_token=payload.qr_code_token,
            status="active",
        )
        self.db.add(location)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateLocationError(
                f"Location code '{payload.location_code}' or QR token already exists"
            ) from exc
        await self.db.refresh(location)
        node_type, warehouse_guid, floor_guid = await self._node_context_for(location.layout_node_guid)
        return self._apply_display_fields(location, node_type, warehouse_guid, floor_guid)

    async def update(
        self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: WhLayoutNodeLocationUpdate
    ) -> WhLayoutNodeLocation | None:
        location = await self.get_by_guid(guid, tenant_guid)
        if location is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(location, field, value)

        await self.db.commit()
        await self.db.refresh(location)
        # Rebuilt after the refresh: an updated location_code changes the label.
        return self._apply_display_fields(
            location, location.node_type, location.warehouse_guid, location.floor_guid
        )

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        location = await self.get_by_guid(guid, tenant_guid)
        if location is None:
            return False
        await self.db.delete(location)
        await self.db.commit()
        return True
