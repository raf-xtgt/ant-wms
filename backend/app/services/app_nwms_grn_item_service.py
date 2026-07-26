import uuid

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_grn_item_model import GrnItem
from app.models.app_nwms_grn_model import Grn
from app.models.app_nwms_inventory_batch_model import InventoryBatch
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.schemas.app_nwms_grn_item_schema import GrnItemCreate, GrnItemUpdate


class MissingWarehouseError(Exception):
    pass


class GrnItemService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> GrnItem | None:
        result = await self.db.execute(
            select(GrnItem).where(GrnItem.guid == guid, GrnItem.tenant_guid == tenant_guid)
        )
        return result.scalar_one_or_none()

    async def list_items(
        self, tenant_guid: uuid.UUID, grn_guid: uuid.UUID | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[GrnItem], int]:
        query = select(GrnItem).where(GrnItem.tenant_guid == tenant_guid)
        count_query = select(func.count(GrnItem.guid)).where(GrnItem.tenant_guid == tenant_guid)

        if grn_guid:
            query = query.where(GrnItem.grn_guid == grn_guid)
            count_query = count_query.where(GrnItem.grn_guid == grn_guid)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(GrnItem.created_date).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: GrnItemCreate, tenant_guid: uuid.UUID) -> GrnItem:
        """Receives a GRN line item, and mirrors the inventory-upload pattern:

        every received quantity becomes an unlocated `Inventory` row plus a
        `PutawayTask` so it surfaces on the Putaway tab, not just in the GRN.
        """
        grn_result = await self.db.execute(
            select(Grn).where(Grn.guid == payload.grn_guid, Grn.tenant_guid == tenant_guid)
        )
        grn = grn_result.scalar_one_or_none()
        if grn is None or grn.warehouse_guid is None:
            raise MissingWarehouseError("GRN has no warehouse set, cannot receive items against it.")

        batch_guid: uuid.UUID | None = None
        if payload.batch_number:
            # batch_number is unique per tenant (idx_batch_number_tenant), not per
            # product — reuse an existing batch rather than risk a duplicate-key
            # error on insert.
            batch_result = await self.db.execute(
                select(InventoryBatch).where(
                    InventoryBatch.tenant_guid == tenant_guid,
                    InventoryBatch.batch_number == payload.batch_number,
                )
            )
            batch = batch_result.scalar_one_or_none()
            if batch is None:
                batch = InventoryBatch(
                    tenant_guid=tenant_guid,
                    product_guid=payload.product_guid,
                    batch_number=payload.batch_number,
                    expiration_date=payload.expiration_date,
                )
                self.db.add(batch)
                await self.db.flush()
            batch_guid = batch.guid

        item = GrnItem(
            tenant_guid=tenant_guid,
            grn_guid=payload.grn_guid,
            product_guid=payload.product_guid,
            batch_number=payload.batch_number,
            expiration_date=payload.expiration_date,
            quantity_received=payload.quantity_received,
            quantity_stored=0,
            target_location_guid=payload.target_location_guid,
            ai_confidence=payload.ai_confidence,
            ai_allocation_rationale=payload.ai_allocation_rationale,
        )
        self.db.add(item)
        await self.db.flush()

        inventory = Inventory(
            tenant_guid=tenant_guid,
            product_guid=payload.product_guid,
            batch_guid=batch_guid,
            layout_node_location_guid=None,
            quantity_on_hand=payload.quantity_received,
        )
        self.db.add(inventory)
        await self.db.flush()

        # A target_location_guid provided at receipt time means the location is
        # already known — skip the unallocated state instead of manufacturing an
        # extra assign-location step for something already decided.
        already_targeted = payload.target_location_guid is not None
        self.db.add(
            PutawayTask(
                tenant_guid=tenant_guid,
                warehouse_guid=grn.warehouse_guid,
                product_guid=payload.product_guid,
                batch_guid=batch_guid,
                source="grn_item",
                source_guid=item.guid,
                quantity=payload.quantity_received,
                inventory_guid=inventory.guid,
                suggested_location_guid=payload.target_location_guid,
                status="allocated" if already_targeted else "pending",
            )
        )

        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: GrnItemUpdate) -> GrnItem | None:
        item = await self.get_by_guid(guid, tenant_guid)
        if item is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(item, field, value)

        await self.db.commit()
        await self.db.refresh(item)
        return item

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        item = await self.get_by_guid(guid, tenant_guid)
        if item is None:
            return False
        await self.db.delete(item)
        await self.db.commit()
        return True
