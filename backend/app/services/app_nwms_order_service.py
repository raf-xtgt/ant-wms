import logging
import uuid

from sqlalchemy import select, func, BigInteger
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_order_item_model import OrderItem
from app.models.app_nwms_order_model import Order
from app.models.app_nwms_picking_route_model import PickingRoute
from app.models.app_nwms_picking_step_model import PickingStep
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.schemas.app_nwms_order_schema import OrderCreate, OrderUpdate


logger = logging.getLogger(__name__)


ORDER_NUMBER_START = 10000


class DuplicateOrderError(Exception):
    pass


class OrderNotPendingError(Exception):
    pass


class AgenticGenerationUnavailableError(Exception):
    pass


class UnresolvableLocationError(Exception):
    """No located inventory backs one or more of the order's lines.

    Also covers an order with no lines at all — there is nothing to route either way.
    """

    def __init__(self, skus: list[str]) -> None:
        self.skus = skus
        super().__init__(
            "No located inventory in this order's warehouse for: " + ", ".join(skus)
            if skus
            else "Order has no line items to build a picking route from"
        )


class RouteNotCompletedError(Exception):
    pass


class OrderNotPackedError(Exception):
    pass


class OrderService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _next_order_number(self, tenant_guid: uuid.UUID) -> str:
        """Return the next order_number for this tenant ("10000" upwards, no prefix)."""
        result = await self.db.execute(
            select(func.max(func.cast(Order.order_number, BigInteger))).where(
                Order.tenant_guid == tenant_guid,
                Order.order_number.isnot(None),
            )
        )
        current_max = result.scalar_one_or_none()
        if current_max is None:
            current_max = ORDER_NUMBER_START - 1
        return str(current_max + 1)

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> Order | None:
        result = await self.db.execute(
            select(Order).where(Order.guid == guid, Order.tenant_guid == tenant_guid)
        )
        order = result.scalar_one_or_none()
        if order is not None:
            await self._apply_list_columns([order])
        return order

    async def _apply_list_columns(self, orders: list[Order]) -> list[Order]:
        """Resolve the list view's Items and Route columns in two batched queries.

        Transient attributes rather than mapped columns — the same shape GrnService
        uses for item_count, so the list renders without the client fetching every
        order's lines and routes one by one.
        """
        guids = [order.guid for order in orders]
        counts: dict[uuid.UUID, int] = {}
        methods: dict[uuid.UUID, str] = {}

        if guids:
            count_result = await self.db.execute(
                select(OrderItem.order_guid, func.count(OrderItem.guid))
                .where(OrderItem.order_guid.in_(guids))
                .group_by(OrderItem.order_guid)
            )
            counts = {row[0]: int(row[1]) for row in count_result.all()}

            # Oldest first so the newest route overwrites — the column shows the
            # most recent generation_method per order.
            route_result = await self.db.execute(
                select(PickingRoute.order_guid, PickingRoute.generation_method)
                .where(PickingRoute.order_guid.in_(guids))
                .order_by(PickingRoute.created_date)
            )
            methods = {row[0]: row[1] for row in route_result.all()}

        for order in orders:
            order.item_count = counts.get(order.guid, 0)
            order.route_generation_method = methods.get(order.guid)
        return orders

    async def list_orders(
        self,
        tenant_guid: uuid.UUID,
        status: str | None = None,
        channel: str | None = None,
        search: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[Order], int]:
        query = select(Order).where(Order.tenant_guid == tenant_guid)
        count_query = select(func.count(Order.guid)).where(Order.tenant_guid == tenant_guid)

        filters = []
        if status:
            filters.append(Order.status == status)
        if channel:
            filters.append(Order.channel == channel)
        if search and search.strip():
            filters.append(Order.order_number.ilike(f"%{search.strip()}%"))

        for condition in filters:
            query = query.where(condition)
            count_query = count_query.where(condition)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(Order.created_date.desc()).offset(skip).limit(limit)
        )
        orders = list(result.scalars())
        await self._apply_list_columns(orders)
        return orders, total

    async def list_channels(self, tenant_guid: uuid.UUID) -> list[str]:
        """Distinct non-empty channels, for the list view's Channel filter."""
        result = await self.db.execute(
            select(Order.channel)
            .where(Order.tenant_guid == tenant_guid, Order.channel.isnot(None))
            .distinct()
            .order_by(Order.channel)
        )
        return [row[0] for row in result.all() if row[0]]

    async def create(self, payload: OrderCreate, tenant_guid: uuid.UUID) -> Order:
        order_number = await self._next_order_number(tenant_guid)
        order = Order(
            tenant_guid=tenant_guid,
            warehouse_guid=payload.warehouse_guid,
            buyer_entity_guid=payload.buyer_entity_guid,
            order_number=order_number,
            channel=payload.channel,
            status="pending",
        )
        if payload.order_date:
            order.order_date = payload.order_date

        self.db.add(order)
        try:
            await self.db.commit()
        except IntegrityError as exc:
            await self.db.rollback()
            raise DuplicateOrderError(
                f"Order number '{order_number}' already exists for this tenant"
            ) from exc
        await self.db.refresh(order)
        return order

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: OrderUpdate) -> Order | None:
        order = await self.get_by_guid(guid, tenant_guid)
        if order is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(order, field, value)

        await self.db.commit()
        await self.db.refresh(order)
        return order

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        order = await self.get_by_guid(guid, tenant_guid)
        if order is None:
            return False
        await self.db.delete(order)
        await self.db.commit()
        return True

    async def _best_locations_for_products(
        self,
        product_guids: list[uuid.UUID],
        warehouse_guid: uuid.UUID,
        tenant_guid: uuid.UUID,
    ) -> dict[uuid.UUID, WhLayoutNodeLocation]:
        """Pick each product's fullest located bin in this warehouse.

        One query for every line rather than one per line — the same batching the
        GRN service uses for item counts. Ordering by quantity_on_hand ascending and
        overwriting as we go leaves the highest quantity per product as the winner.
        """
        if not product_guids:
            return {}

        result = await self.db.execute(
            select(Inventory.product_guid, WhLayoutNodeLocation)
            .join(
                WhLayoutNodeLocation,
                WhLayoutNodeLocation.guid == Inventory.layout_node_location_guid,
            )
            .join(WhLayoutNode, WhLayoutNode.guid == WhLayoutNodeLocation.layout_node_guid)
            .where(
                Inventory.tenant_guid == tenant_guid,
                Inventory.product_guid.in_(product_guids),
                Inventory.layout_node_location_guid.isnot(None),
                WhLayoutNode.warehouse_guid == warehouse_guid,
            )
            .order_by(Inventory.quantity_on_hand)
        )
        return {row[0]: row[1] for row in result.all()}

    async def generate_picking_route(
        self,
        order_guid: uuid.UUID,
        tenant_guid: uuid.UUID,
        generation_method: str = "deterministic",
    ) -> PickingRoute | None:
        """Turn a pending order's lines into an ordered walk of the warehouse floor.

        All-or-nothing: a line with no located stock aborts the whole thing rather
        than producing a route a picker cannot finish.
        """
        order = await self.get_by_guid(order_guid, tenant_guid)
        if order is None:
            return None

        # A route is generated once, out of Pending. Regenerating against a route
        # a picker has already started would orphan their recorded quantities.
        if order.status != "pending":
            raise OrderNotPendingError(
                f"Order '{order.order_number}' is {order.status}, a picking route can only "
                "be generated while it is pending"
            )

        # PRD §3.8's toggle point — the Warehouse Optimization agent that would
        # serve this does not exist yet, so fail loudly rather than silently
        # handing back a deterministic route labelled 'agentic'.
        if generation_method == "agentic":
            raise AgenticGenerationUnavailableError(
                "Agentic route generation is not available yet — no optimization agent "
                "is deployed. Use 'deterministic'."
            )

        items_result = await self.db.execute(
            select(OrderItem).where(
                OrderItem.order_guid == order.guid,
                OrderItem.tenant_guid == tenant_guid,
            )
        )
        items = list(items_result.scalars())

        locations = await self._best_locations_for_products(
            [item.product_guid for item in items], order.warehouse_guid, tenant_guid
        )

        unresolved = [item for item in items if item.product_guid not in locations]
        if unresolved or not items:
            skus_result = await self.db.execute(
                select(Product.guid, Product.sku).where(
                    Product.guid.in_([item.product_guid for item in unresolved])
                )
            )
            sku_by_guid = {row[0]: row[1] for row in skus_result.all()}
            raise UnresolvableLocationError(
                sorted(
                    sku_by_guid.get(item.product_guid, str(item.product_guid))
                    for item in unresolved
                )
            )

        # Walk the floor in storage order so the picker never doubles back.
        ordered = sorted(
            items,
            key=lambda item: (
                locations[item.product_guid].row_code,
                locations[item.product_guid].aisle_code,
                locations[item.product_guid].shelf_number,
                locations[item.product_guid].bin_number,
            ),
        )

        route = PickingRoute(
            tenant_guid=tenant_guid,
            order_guid=order.guid,
            status="generated",
            generation_method="deterministic",
        )
        self.db.add(route)
        await self.db.flush()  # Assign guid

        for sequence, item in enumerate(ordered, start=1):
            self.db.add(
                PickingStep(
                    tenant_guid=tenant_guid,
                    route_guid=route.guid,
                    step_sequence=sequence,
                    product_guid=item.product_guid,
                    location_guid=locations[item.product_guid].guid,
                    quantity_to_pick=item.quantity_requested,
                    quantity_actually_picked=0,
                    status="pending",
                )
            )

        order.status = "picking"

        await self.db.commit()
        await self.db.refresh(route)
        return route

    async def get_discrepancy_report(
        self, order_guid: uuid.UUID, tenant_guid: uuid.UUID
    ) -> dict | None:
        """Compare requested against picked, per line. Computed on demand, never stored."""
        order = await self.get_by_guid(order_guid, tenant_guid)
        if order is None:
            return None

        result = await self.db.execute(
            select(OrderItem, Product.sku, Product.name)
            .join(Product, Product.guid == OrderItem.product_guid)
            .where(
                OrderItem.order_guid == order.guid,
                OrderItem.tenant_guid == tenant_guid,
            )
            .order_by(Product.sku)
        )

        items = [
            {
                "product_guid": item.product_guid,
                "product_sku": sku,
                "product_name": name,
                "quantity_requested": item.quantity_requested,
                "quantity_picked": item.quantity_picked,
                "delta": item.quantity_picked - item.quantity_requested,
            }
            for item, sku, name in result.all()
        ]

        return {
            "items": items,
            "has_shortages": any(line["delta"] < 0 for line in items),
        }

    async def confirm_packing(
        self, order_guid: uuid.UUID, tenant_guid: uuid.UUID
    ) -> Order | None:
        """Move a fully picked order to Packed."""
        order = await self.get_by_guid(order_guid, tenant_guid)
        if order is None:
            return None

        route_result = await self.db.execute(
            select(PickingRoute).where(
                PickingRoute.order_guid == order.guid,
                PickingRoute.tenant_guid == tenant_guid,
            )
        )
        route = route_result.scalars().first()

        # No route at all reads the same as an unfinished one — nothing has been
        # picked, so there is nothing to pack.
        if route is None or route.status != "completed":
            raise RouteNotCompletedError(
                f"Order '{order.order_number}' cannot be packed until its picking route "
                "is completed"
            )

        order.status = "packed"
        await self.db.commit()
        await self.db.refresh(order)
        return order

    async def _decrement_inventory_for_shipped_order(self, order: Order) -> None:
        """FR-3.9.14: reduce quantity_on_hand for every picking step's actual pick.

        A picking step records product + location + quantity but no batch, while
        app_nwms_inventory can hold several rows at the same (product, location)
        that differ only by batch. Nothing in the pick tells us which batch left the
        bin, so we resolve it FIFO on last_movement_date — oldest stock ships first,
        the same inventory-aging notion used elsewhere in this system.

        No commit here: the caller owns the transaction, so a failure rolls back the
        shipment rather than leaving an order shipped with stock never reduced.
        """
        route_result = await self.db.execute(
            select(PickingRoute).where(
                PickingRoute.order_guid == order.guid,
                PickingRoute.tenant_guid == order.tenant_guid,
            )
        )
        route = route_result.scalars().first()
        if route is None:
            return  # Nothing was ever picked, so there is nothing to decrement.

        steps_result = await self.db.execute(
            select(PickingStep).where(
                PickingStep.route_guid == route.guid,
                PickingStep.tenant_guid == order.tenant_guid,
                PickingStep.quantity_actually_picked > 0,
            )
        )

        for step in steps_result.scalars():
            remaining = step.quantity_actually_picked
            inventory_result = await self.db.execute(
                select(Inventory)
                .where(
                    Inventory.tenant_guid == order.tenant_guid,
                    Inventory.product_guid == step.product_guid,
                    Inventory.layout_node_location_guid == step.location_guid,
                    Inventory.quantity_on_hand > 0,
                )
                .order_by(Inventory.last_movement_date.asc())
            )

            for inventory in inventory_result.scalars():
                if remaining <= 0:
                    break
                take = min(remaining, inventory.quantity_on_hand)
                inventory.quantity_on_hand -= take
                inventory.last_movement_date = func.now()
                remaining -= take

            if remaining > 0:
                # Known limitation: an order reserves no stock at creation time, so
                # located stock can be consumed between picking and shipping in a way
                # this model cannot reconcile. The goods have physically left — a
                # logged discrepancy beats refusing to record the shipment.
                logger.warning(
                    "Order %s shipped but %d units of product %s at location %s could "
                    "not be decremented — located stock insufficient",
                    order.order_number,
                    remaining,
                    step.product_guid,
                    step.location_guid,
                )

    async def mark_shipped(
        self, order_guid: uuid.UUID, tenant_guid: uuid.UUID
    ) -> Order | None:
        """Move a packed order to Shipped, drawing the picked stock out of inventory."""
        order = await self.get_by_guid(order_guid, tenant_guid)
        if order is None:
            return None

        if order.status != "packed":
            raise OrderNotPackedError(
                f"Order '{order.order_number}' is {order.status}, only a packed order "
                "can be marked shipped"
            )

        order.status = "shipped"
        await self._decrement_inventory_for_shipped_order(order)
        await self.db.commit()
        await self.db.refresh(order)
        return order
