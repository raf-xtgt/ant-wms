import uuid

from sqlalchemy import select, func, BigInteger
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_grn_item_model import GrnItem
from app.models.app_nwms_grn_model import Grn
from app.models.app_nwms_inventory_batch_model import InventoryBatch
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.schemas.app_nwms_grn_schema import GrnCreate, GrnUpdate


GRN_NUMBER_PREFIX = "GRN-"
GRN_NUMBER_START = 10000


class DuplicateGrnError(Exception):
    pass


class GrnAlreadyFinalizedError(Exception):
    pass


class GrnFinalizedError(Exception):
    pass


class GrnWarehouseLockedError(Exception):
    pass


class GrnService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _next_grn_number(self, tenant_guid: uuid.UUID) -> str:
        """Return the next grn_number for this tenant ("GRN-10000" upwards)."""
        result = await self.db.execute(
            select(
                func.max(
                    func.cast(func.substr(Grn.grn_number, len(GRN_NUMBER_PREFIX) + 1), BigInteger)
                )
            ).where(
                Grn.tenant_guid == tenant_guid,
                Grn.grn_number.isnot(None),
            )
        )
        current_max = result.scalar_one_or_none()
        if current_max is None:
            current_max = GRN_NUMBER_START - 1
        return f"{GRN_NUMBER_PREFIX}{current_max + 1}"

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> Grn | None:
        result = await self.db.execute(
            select(Grn).where(Grn.guid == guid, Grn.tenant_guid == tenant_guid)
        )
        grn = result.scalar_one_or_none()
        if grn is not None:
            await self._apply_item_counts([grn])
        return grn

    async def _item_counts(self, grn_guids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """Returns {grn_guid: line item count} in one query, for the list view's Items column."""
        if not grn_guids:
            return {}
        result = await self.db.execute(
            select(GrnItem.grn_guid, func.count(GrnItem.guid))
            .where(GrnItem.grn_guid.in_(grn_guids))
            .group_by(GrnItem.grn_guid)
        )
        return {row[0]: int(row[1]) for row in result.all()}

    async def _apply_item_counts(self, grns: list[Grn]) -> list[Grn]:
        counts = await self._item_counts([grn.guid for grn in grns])
        for grn in grns:
            grn.item_count = counts.get(grn.guid, 0)
        return grns

    async def list_grns(
        self,
        tenant_guid: uuid.UUID,
        status: str | None = None,
        doc_status: str | None = None,
        warehouse_guid: uuid.UUID | None = None,
        search: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[Grn], int]:
        query = select(Grn).where(Grn.tenant_guid == tenant_guid)
        count_query = select(func.count(Grn.guid)).where(Grn.tenant_guid == tenant_guid)

        filters = []
        if status:
            filters.append(Grn.status == status)
        if doc_status:
            filters.append(Grn.doc_status == doc_status)
        if warehouse_guid:
            filters.append(Grn.warehouse_guid == warehouse_guid)
        if search and search.strip():
            filters.append(Grn.grn_number.ilike(f"%{search.strip()}%"))

        for condition in filters:
            query = query.where(condition)
            count_query = count_query.where(condition)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(Grn.created_date.desc()).offset(skip).limit(limit)
        )
        grns = list(result.scalars())
        await self._apply_item_counts(grns)
        return grns, total

    async def create(self, payload: GrnCreate, tenant_guid: uuid.UUID) -> Grn:
        grn_number = await self._next_grn_number(tenant_guid)
        grn = Grn(
            tenant_guid=tenant_guid,
            grn_number=grn_number,
            uploaded_by=payload.uploaded_by,
            warehouse_guid=payload.warehouse_guid,
            status="uploaded",
            doc_status="DRAFT",
        )
        self.db.add(grn)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateGrnError(
                f"GRN number '{grn_number}' already exists for this tenant"
            ) from exc
        await self.db.refresh(grn)
        return grn

    async def create_downstream_records(self, grn: Grn, items: list[GrnItem]) -> None:
        """Materialize a finalized GRN's line items into stock and work.

        Every received quantity becomes an unlocated `Inventory` row plus a
        `PutawayTask`, so it surfaces on the Putaway tab and not just in the GRN.
        Deliberately does not commit — the caller commits this alongside the GRN's
        own state change so a finalize is all-or-nothing.
        """
        for item in items:
            batch_guid: uuid.UUID | None = None
            if item.batch_number:
                # batch_number is unique per tenant (idx_batch_number_tenant), not per
                # product — reuse an existing batch rather than risk a duplicate-key
                # error on insert.
                batch_result = await self.db.execute(
                    select(InventoryBatch).where(
                        InventoryBatch.tenant_guid == grn.tenant_guid,
                        InventoryBatch.batch_number == item.batch_number,
                    )
                )
                batch = batch_result.scalar_one_or_none()
                if batch is None:
                    batch = InventoryBatch(
                        tenant_guid=grn.tenant_guid,
                        product_guid=item.product_guid,
                        batch_number=item.batch_number,
                        expiration_date=item.expiration_date,
                    )
                    self.db.add(batch)
                    await self.db.flush()
                batch_guid = batch.guid

            inventory = Inventory(
                tenant_guid=grn.tenant_guid,
                product_guid=item.product_guid,
                batch_guid=batch_guid,
                layout_node_location_guid=None,
                quantity_on_hand=item.quantity_received,
            )
            self.db.add(inventory)
            await self.db.flush()

            # A target_location_guid set on the line means the location is already
            # known — skip the unallocated state instead of manufacturing an extra
            # assign-location step for something already decided.
            already_targeted = item.target_location_guid is not None
            self.db.add(
                PutawayTask(
                    tenant_guid=grn.tenant_guid,
                    warehouse_guid=grn.warehouse_guid,
                    product_guid=item.product_guid,
                    batch_guid=batch_guid,
                    source="grn_item",
                    source_guid=item.guid,
                    quantity=item.quantity_received,
                    inventory_guid=inventory.guid,
                    suggested_location_guid=item.target_location_guid,
                    status="allocated" if already_targeted else "pending",
                )
            )

    async def finalize(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> Grn | None:
        """Move a DRAFT GRN to FINAL, generating its downstream stock and tasks."""
        grn = await self.get_by_guid(guid, tenant_guid)
        if grn is None:
            return None
        if grn.doc_status != "DRAFT":
            raise GrnAlreadyFinalizedError(
                f"GRN '{grn.grn_number}' is already {grn.doc_status}, it cannot be finalized again"
            )

        items_result = await self.db.execute(
            select(GrnItem).where(
                GrnItem.grn_guid == grn.guid,
                GrnItem.tenant_guid == tenant_guid,
            )
        )
        items = list(items_result.scalars())

        await self.create_downstream_records(grn, items)
        grn.doc_status = "FINAL"

        await self.db.commit()
        await self.db.refresh(grn)
        await self._apply_item_counts([grn])
        return grn

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: GrnUpdate) -> Grn | None:
        grn = await self.get_by_guid(guid, tenant_guid)
        if grn is None:
            return None
        if grn.doc_status == "FINAL":
            raise GrnFinalizedError(f"GRN '{grn.grn_number}' is finalized and can no longer be edited")

        update_data = payload.model_dump(exclude_unset=True)

        # The warehouse decides where a line item's putaway task lands, so moving it
        # after lines exist would silently retarget them — lock it at the first line.
        new_warehouse_guid = update_data.get("warehouse_guid", grn.warehouse_guid)
        if new_warehouse_guid != grn.warehouse_guid and await self._has_items(guid, tenant_guid):
            raise GrnWarehouseLockedError(
                f"GRN '{grn.grn_number}' already has line items, its warehouse can no longer be changed"
            )

        for field, value in update_data.items():
            setattr(grn, field, value)

        await self.db.commit()
        await self.db.refresh(grn)
        await self._apply_item_counts([grn])
        return grn

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        grn = await self.get_by_guid(guid, tenant_guid)
        if grn is None:
            return False
        if grn.doc_status == "FINAL":
            raise GrnFinalizedError(f"GRN '{grn.grn_number}' is finalized and can no longer be deleted")
        await self.db.delete(grn)
        await self.db.commit()
        return True

    async def _has_items(self, grn_guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        result = await self.db.execute(
            select(func.count(GrnItem.guid)).where(
                GrnItem.grn_guid == grn_guid,
                GrnItem.tenant_guid == tenant_guid,
            )
        )
        return result.scalar_one() > 0
