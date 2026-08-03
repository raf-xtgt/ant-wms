"""Deterministic 2-way matching between a purchase order and a goods receipt.

Not an agent, and deliberately so (agent_specifications.md §9): comparing two
structured line-item lists by product and quantity is exact arithmetic, not
judgment — there is nothing here for an LLM to be right or wrong about the way
column-mapping or demand classification are. It still writes to DataHub under its
own traceable identity (``ACTOR_PROCUREMENT``), because the two-store rule holds
regardless of whether an LLM produced the write.

The only I/O here is Postgres. Nothing is read from DataHub: every product being
compared already exists in Postgres by definition, since both a PO line and a GRN
line reference ``app_nwms_product.guid`` directly.

This service deliberately does not commit. `GrnService.finalize()` commits the
match alongside the GRN's own state change, so a finalize stays all-or-nothing —
receiving exceptions included.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_grn_item_model import GrnItem
from app.models.app_nwms_grn_model import Grn
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_purchase_order_item_model import PurchaseOrderItem
from app.models.app_nwms_purchase_order_model import PurchaseOrder

# The three outcomes a GRN line can have against its linked PO (§9 steps 2-4).
MATCH_STATUS_MATCHED = "matched"
MATCH_STATUS_QUANTITY_VARIANCE = "quantity_variance"
MATCH_STATUS_RECEIVING_EXCEPTION = "receiving_exception"

# PO status values, derived from how much of the PO has actually been received.
PO_STATUS_OPEN = "open"
PO_STATUS_PARTIALLY_RECEIVED = "partially_received"
PO_STATUS_CLOSED = "closed"


@dataclass(frozen=True)
class ItemMatchResult:
    """One GRN line's outcome, carrying everything the DataHub write needs.

    The SKU and product name are resolved here rather than by the publisher: the
    matching step is already holding the Postgres session, and making the
    publisher re-query would put a database read inside a thread that exists to
    do HTTP.
    """

    grn_item_guid: uuid.UUID
    product_guid: uuid.UUID
    sku: str
    product_name: str
    match_status: str
    matched_po_item_guid: uuid.UUID | None
    quantity_received: int
    # None for a receiving exception — there is no PO line to have ordered anything.
    quantity_ordered: int | None = None
    quantity_outstanding_before: int | None = None
    variance_delta: int | None = None

    @property
    def is_exception(self) -> bool:
        return self.match_status == MATCH_STATUS_RECEIVING_EXCEPTION


@dataclass
class MatchOutcome:
    """What `GrnService.finalize()` needs to know to finish the receipt."""

    # Lines that may proceed to create_downstream_records() — matched and
    # quantity-variance both count: real goods arrived and need a location.
    eligible_items: list[GrnItem] = field(default_factory=list)
    # Lines held back pending human resolution. No Inventory/PutawayTask row.
    exception_items: list[GrnItem] = field(default_factory=list)
    results: list[ItemMatchResult] = field(default_factory=list)
    po_status: str = PO_STATUS_OPEN

    @property
    def matched_count(self) -> int:
        return sum(1 for r in self.results if r.match_status == MATCH_STATUS_MATCHED)

    @property
    def variance_count(self) -> int:
        return sum(
            1 for r in self.results if r.match_status == MATCH_STATUS_QUANTITY_VARIANCE
        )

    @property
    def exception_count(self) -> int:
        return sum(1 for r in self.results if r.is_exception)


class PurchaseOrderMatchingService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def match_grn_items(
        self, grn: Grn, items: list[GrnItem], po: PurchaseOrder
    ) -> MatchOutcome:
        """Per FR-3.13.4/5/6. Returns which items are eligible for
        create_downstream_records() and which are exceptions."""
        po_items = await self._load_po_items(po)
        # One PO line per product — a PO that ordered the same product on two
        # lines would be ambiguous to receive against, so the first line wins and
        # the ordering is stable (by created_date) rather than arbitrary.
        by_product: dict[uuid.UUID, PurchaseOrderItem] = {}
        for po_item in po_items:
            by_product.setdefault(po_item.product_guid, po_item)

        products = await self._load_products(
            {item.product_guid for item in items}, grn.tenant_guid
        )

        outcome = MatchOutcome()

        for item in items:
            product = products.get(item.product_guid)
            sku = product.sku if product else str(item.product_guid)
            product_name = product.name if product else ""

            po_item = by_product.get(item.product_guid)

            if po_item is None:
                # §9 step 4 — the SKU is not on this PO at all. Flagged, not
                # silently created and not silently rejected.
                item.match_status = MATCH_STATUS_RECEIVING_EXCEPTION
                item.matched_po_item_guid = None
                outcome.exception_items.append(item)
                outcome.results.append(
                    ItemMatchResult(
                        grn_item_guid=item.guid,
                        product_guid=item.product_guid,
                        sku=sku,
                        product_name=product_name,
                        match_status=MATCH_STATUS_RECEIVING_EXCEPTION,
                        matched_po_item_guid=None,
                        quantity_received=item.quantity_received,
                    )
                )
                continue

            outstanding_before = po_item.quantity_ordered - po_item.quantity_received
            # A partial receipt (received < outstanding) is normal mid-fulfillment
            # behavior on a multi-delivery PO (FR-3.13.8) — not an anomaly, so it
            # is "matched" like a full close-out is. Only receiving *more* than
            # what is actually outstanding is a genuine variance: an over-receipt
            # against this line, whether from a data-entry error or a supplier
            # over-shipping. Equality was the original rule; it silently flagged
            # every partial shipment as a variance, contradicting the very
            # multi-delivery scenario this PO status logic exists to support.
            if item.quantity_received <= outstanding_before:
                match_status = MATCH_STATUS_MATCHED
            else:
                match_status = MATCH_STATUS_QUANTITY_VARIANCE

            item.match_status = match_status
            item.matched_po_item_guid = po_item.guid
            # Accumulate for both outcomes — a variance still physically arrived,
            # and it is what makes a multi-delivery PO converge on closed.
            po_item.quantity_received += item.quantity_received

            outcome.eligible_items.append(item)
            outcome.results.append(
                ItemMatchResult(
                    grn_item_guid=item.guid,
                    product_guid=item.product_guid,
                    sku=sku,
                    product_name=product_name,
                    match_status=match_status,
                    matched_po_item_guid=po_item.guid,
                    quantity_received=item.quantity_received,
                    quantity_ordered=po_item.quantity_ordered,
                    quantity_outstanding_before=outstanding_before,
                    variance_delta=item.quantity_received - outstanding_before,
                )
            )

        po.status = self._recompute_po_status(po_items)
        outcome.po_status = po.status
        return outcome

    async def _load_po_items(self, po: PurchaseOrder) -> list[PurchaseOrderItem]:
        result = await self.db.execute(
            select(PurchaseOrderItem)
            .where(
                PurchaseOrderItem.po_guid == po.guid,
                PurchaseOrderItem.tenant_guid == po.tenant_guid,
            )
            .order_by(PurchaseOrderItem.created_date)
        )
        return list(result.scalars())

    async def _load_products(
        self, product_guids: set[uuid.UUID], tenant_guid: uuid.UUID
    ) -> dict[uuid.UUID, Product]:
        if not product_guids:
            return {}
        result = await self.db.execute(
            select(Product).where(
                Product.guid.in_(product_guids), Product.tenant_guid == tenant_guid
            )
        )
        return {product.guid: product for product in result.scalars()}

    @staticmethod
    def _recompute_po_status(po_items: list[PurchaseOrderItem]) -> str:
        """Derive the PO's status from its line items' receipt progress.

        A PO with no lines stays open — there is nothing to have received.
        """
        if not po_items:
            return PO_STATUS_OPEN
        if all(item.quantity_received >= item.quantity_ordered for item in po_items):
            return PO_STATUS_CLOSED
        if any(item.quantity_received > 0 for item in po_items):
            return PO_STATUS_PARTIALLY_RECEIVED
        return PO_STATUS_OPEN
