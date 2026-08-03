import uuid

from sqlalchemy import select, func, BigInteger
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_purchase_order_item_model import PurchaseOrderItem
from app.models.app_nwms_purchase_order_model import PurchaseOrder
from app.schemas.app_nwms_purchase_order_schema import (
    PurchaseOrderCreate,
    PurchaseOrderUpdate,
)


PO_NUMBER_PREFIX = "PO-"
PO_NUMBER_START = 10000


class DuplicatePurchaseOrderError(Exception):
    pass


class PurchaseOrderAlreadyFinalizedError(Exception):
    pass


class PurchaseOrderFinalizedError(Exception):
    pass


class PurchaseOrderService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _next_po_number(self, tenant_guid: uuid.UUID) -> str:
        """Return the next po_number for this tenant ("PO-10000" upwards)."""
        result = await self.db.execute(
            select(
                func.max(
                    func.cast(
                        func.substr(PurchaseOrder.po_number, len(PO_NUMBER_PREFIX) + 1),
                        BigInteger,
                    )
                )
            ).where(
                PurchaseOrder.tenant_guid == tenant_guid,
                PurchaseOrder.po_number.isnot(None),
            )
        )
        current_max = result.scalar_one_or_none()
        if current_max is None:
            current_max = PO_NUMBER_START - 1
        return f"{PO_NUMBER_PREFIX}{current_max + 1}"

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> PurchaseOrder | None:
        result = await self.db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.guid == guid, PurchaseOrder.tenant_guid == tenant_guid
            )
        )
        po = result.scalar_one_or_none()
        if po is not None:
            await self._apply_item_counts([po])
        return po

    async def _item_counts(self, po_guids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """Returns {po_guid: line item count} in one query, for the list view's Items column."""
        if not po_guids:
            return {}
        result = await self.db.execute(
            select(PurchaseOrderItem.po_guid, func.count(PurchaseOrderItem.guid))
            .where(PurchaseOrderItem.po_guid.in_(po_guids))
            .group_by(PurchaseOrderItem.po_guid)
        )
        return {row[0]: int(row[1]) for row in result.all()}

    async def _apply_item_counts(self, pos: list[PurchaseOrder]) -> list[PurchaseOrder]:
        counts = await self._item_counts([po.guid for po in pos])
        for po in pos:
            po.item_count = counts.get(po.guid, 0)
        return pos

    async def list_purchase_orders(
        self,
        tenant_guid: uuid.UUID,
        status: str | None = None,
        doc_status: str | None = None,
        supplier_entity_guid: uuid.UUID | None = None,
        warehouse_guid: uuid.UUID | None = None,
        search: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[PurchaseOrder], int]:
        query = select(PurchaseOrder).where(PurchaseOrder.tenant_guid == tenant_guid)
        count_query = select(func.count(PurchaseOrder.guid)).where(
            PurchaseOrder.tenant_guid == tenant_guid
        )

        filters = []
        if status:
            filters.append(PurchaseOrder.status == status)
        if doc_status:
            filters.append(PurchaseOrder.doc_status == doc_status)
        if supplier_entity_guid:
            filters.append(PurchaseOrder.supplier_entity_guid == supplier_entity_guid)
        if warehouse_guid:
            filters.append(PurchaseOrder.warehouse_guid == warehouse_guid)
        if search and search.strip():
            filters.append(PurchaseOrder.po_number.ilike(f"%{search.strip()}%"))

        for condition in filters:
            query = query.where(condition)
            count_query = count_query.where(condition)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(PurchaseOrder.created_date.desc()).offset(skip).limit(limit)
        )
        pos = list(result.scalars())
        await self._apply_item_counts(pos)
        return pos, total

    async def create(self, payload: PurchaseOrderCreate, tenant_guid: uuid.UUID) -> PurchaseOrder:
        po_number = await self._next_po_number(tenant_guid)
        po = PurchaseOrder(
            tenant_guid=tenant_guid,
            po_number=po_number,
            supplier_entity_guid=payload.supplier_entity_guid,
            warehouse_guid=payload.warehouse_guid,
            created_by=payload.created_by,
            status="open",
            doc_status="DRAFT",
        )
        self.db.add(po)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicatePurchaseOrderError(
                f"PO number '{po_number}' already exists for this tenant"
            ) from exc
        await self.db.refresh(po)
        await self._apply_item_counts([po])
        return po

    async def finalize(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> PurchaseOrder | None:
        """Move a DRAFT PO to FINAL, locking its line items for editing.

        Deliberately unlike `GrnService.finalize()`: no downstream Postgres rows
        are created here. A purchase order is an expectation that goods will
        arrive, not a record that they did — stock and putaway work are only
        created when a linked GRN is finalized and matched against these lines
        (PRD FR-3.13.2).
        """
        po = await self.get_by_guid(guid, tenant_guid)
        if po is None:
            return None
        if po.doc_status != "DRAFT":
            raise PurchaseOrderAlreadyFinalizedError(
                f"Purchase order '{po.po_number}' is already {po.doc_status}, it cannot be finalized again"
            )

        po.doc_status = "FINAL"

        await self.db.commit()
        await self.db.refresh(po)
        await self._apply_item_counts([po])
        return po

    async def update(
        self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: PurchaseOrderUpdate
    ) -> PurchaseOrder | None:
        po = await self.get_by_guid(guid, tenant_guid)
        if po is None:
            return None
        if po.doc_status == "FINAL":
            raise PurchaseOrderFinalizedError(
                f"Purchase order '{po.po_number}' is finalized and can no longer be edited"
            )

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(po, field, value)

        await self.db.commit()
        await self.db.refresh(po)
        await self._apply_item_counts([po])
        return po

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        po = await self.get_by_guid(guid, tenant_guid)
        if po is None:
            return False
        if po.doc_status == "FINAL":
            raise PurchaseOrderFinalizedError(
                f"Purchase order '{po.po_number}' is finalized and can no longer be deleted"
            )
        await self.db.delete(po)
        await self.db.commit()
        return True
