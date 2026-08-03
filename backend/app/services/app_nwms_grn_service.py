import asyncio
import logging
import uuid

from sqlalchemy import select, func, BigInteger
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_grn_item_model import GrnItem
from app.models.app_nwms_grn_model import Grn
from app.models.app_nwms_inventory_batch_model import InventoryBatch
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_purchase_order_model import PurchaseOrder
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.schemas.app_nwms_grn_schema import GrnCreate, GrnUpdate
from app.services.datahub_procurement_publisher import DataHubProcurementPublisher
from app.services.purchase_order_matching_service import (
    MatchOutcome,
    PurchaseOrderMatchingService,
)

logger = logging.getLogger(__name__)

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


class GrnPurchaseOrderMissingError(Exception):
    pass


class GrnService:
    def __init__(
        self,
        db: AsyncSession,
        matching: PurchaseOrderMatchingService | None = None,
        procurement: DataHubProcurementPublisher | None = None,
    ) -> None:
        self.db = db
        # Constructed eagerly but connects lazily — building them here is what lets
        # a test inject a fake without patching module globals.
        self.matching = matching or PurchaseOrderMatchingService(db)
        self.procurement = procurement or DataHubProcurementPublisher()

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
            po_guid=payload.po_guid,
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
        """Move a DRAFT GRN to FINAL, generating its downstream stock and tasks.

        When the GRN has a linked PO, the 2-way match runs first and gates which
        lines are allowed to produce stock (agent_specifications.md §9): matched
        and quantity-variance lines proceed, receiving exceptions are held back
        for a human. With no linked PO the path is byte-for-byte today's — an
        off-PO/ad-hoc receipt is still fully supported.

        The match, the downstream rows and the doc_status flip all commit
        together, so a finalize stays all-or-nothing, exceptions included. The
        DataHub writes happen strictly after that commit — see
        `_publish_match_to_datahub`.
        """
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

        outcome: MatchOutcome | None = None
        if grn.po_guid is not None:
            po = await self._load_purchase_order(grn.po_guid, tenant_guid)
            outcome = await self.matching.match_grn_items(grn, items, po)
            downstream_items = outcome.eligible_items
        else:
            downstream_items = items

        await self.create_downstream_records(grn, downstream_items)
        grn.doc_status = "FINAL"

        await self.db.commit()
        await self.db.refresh(grn)
        await self._apply_item_counts([grn])

        if outcome is not None:
            await self._publish_match_to_datahub(tenant_guid, outcome)
        return grn

    async def _load_purchase_order(
        self, po_guid: uuid.UUID, tenant_guid: uuid.UUID
    ) -> PurchaseOrder:
        """Load the linked PO, refusing to finalize if it cannot be resolved.

        The FK guarantees the row exists, so the only way to miss is a PO
        belonging to another tenant. Raising rather than silently skipping the
        match matters: a quiet skip would receive every line unmatched, which
        looks identical to a legitimate off-PO receipt in the resulting data.
        """
        result = await self.db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.guid == po_guid,
                PurchaseOrder.tenant_guid == tenant_guid,
            )
        )
        po = result.scalar_one_or_none()
        if po is None:
            raise GrnPurchaseOrderMissingError(
                f"Linked purchase order {po_guid} was not found for this tenant"
            )
        return po

    async def _publish_match_to_datahub(
        self, tenant_guid: uuid.UUID, outcome: MatchOutcome
    ) -> None:
        """Publish each processed line's tag and lineage edge, best-effort.

        Deliberately after the Postgres commit, and deliberately non-fatal: the
        catalog is a separate system with its own failure modes, and the receipt
        has already happened. A GMS outage becomes a logged warning, never a 5xx
        for goods that are physically on the floor. Same reasoning — and same
        `asyncio.to_thread` hop off the event loop for a `requests`-based SDK —
        as the inventory import's publish step.
        """
        for result in outcome.results:
            try:
                published = await asyncio.to_thread(
                    self.procurement.publish_match_result,
                    tenant_guid=tenant_guid,
                    sku=result.sku,
                    product_name=result.product_name,
                    match_status=result.match_status,
                    grn_item_guid=result.grn_item_guid,
                    matched_po_item_guid=result.matched_po_item_guid,
                )
            except Exception as exc:  # noqa: BLE001 - deliberately broad, see docstring
                logger.warning(
                    "DataHub publish failed for GRN item %s: %s", result.grn_item_guid, exc
                )
                continue
            if published.status == "failed":
                logger.warning(
                    "DataHub publish reported failure for GRN item %s: %s",
                    result.grn_item_guid,
                    published.error,
                )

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
