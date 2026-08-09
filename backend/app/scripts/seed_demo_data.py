"""Seed a fresh tenant with everything Part 2 of the demo needs — "Reactive
slotting" (Putaway Planner + Market Trend Analyst + Warehouse Optimization).

This is deliberately a *substrate-only* seed: it writes warehouse geometry,
products, 60 days of shipped-order history, a PO/GRN receipt, and confirmed
physical placement — but it never writes `Product.demand_classification` or
any DataHub tag/lineage directly. The Warehouse Optimization Agent's
`check_staleness()` (`app/services/datahub_optimization_publisher.py`) skips
any SKU without a real `UpstreamLineage` edge from `app_nwms_order` on its
DataHub entity, and that edge is only ever written by a live Market Trend
Analyst cycle — faking the tag in Postgres would make the SKU invisible to
the optimizer. Run the real agent cycles during the demo; this script only
sets the stage so their output is a foregone conclusion.

SKUs use the `ANT-9xxx` range — distinct from the `WDG-1xxx` range used by
`documentation/test-data/inventory_messy_upload.csv` /
`grn_messy_upload.csv`, so both can be uploaded into the same tenant without
collision (the intended demo flow: run this script first, then upload the
two messy CSVs on top of the resulting catalog for the Part 1 pain-point
beat, all in one tenant).

One-shot, not idempotent — re-running creates a second tenant with its own
fresh data rather than updating anything. Run from `backend/` with the venv
active::

    python -m app.scripts.seed_demo_data

Layout is the exact "I-Shaped Flow (Through-Flow)" preset geometry from
`WarehouseLayoutEditor.tsx`'s `buildPreset("i-shaped")`, copied by hand so a
seeded floor renders identically to one built via the UI. Physical placement
is chosen deliberately, not randomly: `Pallet 5` sits closer to
Shipping/Packing Stations than any other node in this layout (confirmed by
computing every node's `_min_distance_to_dispatch` by hand against this
geometry), so it is the one location a `stable-demand` SKU can occupy and
still legitimately rank #1 (`suggest_location.py`'s `DEMAND_BIAS["stable-
demand"] = 1.0`, i.e. plain nearest-wins). The two `declining-demand` SKUs
are placed on the other near-dispatch pallets — `DEMAND_BIAS["declining-
demand"] = -0.8` flips the ranking, so a location that's *good* for
distance-blind stock becomes *bad* for declining stock, guaranteeing a real
mis-slot. The two `trending-up` SKUs sit in the farthest rack (`Rack A1`/
`Rack A2`) for the mirror-image reason (bias `1.5` amplifies the distance
penalty, so "far" is wrong and something closer will always outrank it).
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models import (
    Inventory,
    Order,
    OrderItem,
    Product,
    PutawayTask,
    WhLayoutNodeLocation,
)
from app.schemas.app_nwms_entity_hdr_schema import EntityHdrCreate
from app.schemas.app_nwms_grn_item_schema import GrnItemCreate
from app.schemas.app_nwms_grn_schema import GrnCreate
from app.schemas.app_nwms_product_schema import ProductCreate
from app.schemas.app_nwms_purchase_order_item_schema import PurchaseOrderItemCreate
from app.schemas.app_nwms_purchase_order_schema import PurchaseOrderCreate
from app.schemas.app_nwms_warehouse_schema import WarehouseCreate
from app.schemas.app_nwms_wh_floor_schema import WhFloorCreate
from app.schemas.app_nwms_wh_layout_node_schema import (
    WhLayoutNodeSync,
    WhLayoutNodeSyncItem,
)
from app.services.app_nwms_entity_hdr_service import EntityHdrService
from app.services.app_nwms_grn_item_service import GrnItemService
from app.services.app_nwms_grn_service import GrnService
from app.services.app_nwms_product_service import ProductService
from app.services.app_nwms_purchase_order_item_service import (
    PurchaseOrderItemService,
)
from app.services.app_nwms_purchase_order_service import PurchaseOrderService
from app.services.app_nwms_putaway_task_service import PutawayTaskService
from app.services.app_nwms_warehouse_service import WarehouseService
from app.services.app_nwms_wh_floor_service import WhFloorService
from app.services.app_nwms_wh_layout_node_service import WhLayoutNodeService
from app.services.user_service import UserService

NOW = datetime.now(timezone.utc).replace(tzinfo=None)


def rule(title: str) -> None:
    print(f"\n=== {title}")


def days_ago(n: float) -> datetime:
    return NOW - timedelta(days=n)


# ---------------------------------------------------------------------------
# I-Shaped Flow layout — copied from WarehouseLayoutEditor.tsx buildPreset()
# ---------------------------------------------------------------------------

ZONE_NODES = [
    WhLayoutNodeSyncItem(category="zone", type="receiving", name="Receiving", x=23, y=1, w=14, h=8),
    WhLayoutNodeSyncItem(category="zone", type="shipping", name="Shipping", x=23, y=31, w=14, h=8),
    WhLayoutNodeSyncItem(
        category="zone", type="packing-station", name="Packing Stations", x=26, y=24, w=8, h=6
    ),
]

RACK_NODES = [
    ("Rack A1", 8, 10, "A", "01"),
    ("Rack A2", 8, 15, "A", "02"),
    ("Rack B1", 8, 20, "B", "01"),
    ("Rack C1", 44, 10, "C", "01"),
    ("Rack C2", 44, 15, "C", "02"),
    ("Rack B2", 44, 20, "B", "02"),
]

PALLET_NODES = [
    ("Pallet 1", 21, 10, "P", "01"),
    ("Pallet 2", 25, 10, "P", "02"),
    ("Pallet 3", 29, 10, "P", "03"),
    ("Pallet 4", 21, 20, "P", "04"),
    ("Pallet 5", 25, 20, "P", "05"),
    ("Pallet 6", 29, 20, "P", "06"),
]

SHELF_NODES = [
    ("Shelf 1", 20, 14, "S", "01"),
    ("Shelf 2", 30, 14, "S", "02"),
    ("Shelf 3", 20, 17, "S", "03"),
    ("Shelf 4", 30, 17, "S", "04"),
]


def build_i_shaped_layout() -> list[WhLayoutNodeSyncItem]:
    nodes = list(ZONE_NODES)
    for name, x, y, row, aisle in RACK_NODES:
        nodes.append(
            WhLayoutNodeSyncItem(
                category="storage", type="rack", name=name, x=x, y=y, w=8, h=3,
                row_code=row, aisle_code=aisle, shelves_count=4, bins_per_shelf=3,
            )
        )
    for name, x, y, row, aisle in PALLET_NODES:
        nodes.append(
            WhLayoutNodeSyncItem(
                category="storage", type="pallet", name=name, x=x, y=y, w=3, h=3,
                row_code=row, aisle_code=aisle, shelves_count=1, bins_per_shelf=1,
            )
        )
    for name, x, y, row, aisle in SHELF_NODES:
        nodes.append(
            WhLayoutNodeSyncItem(
                category="storage", type="shelf", name=name, x=x, y=y, w=6, h=2,
                row_code=row, aisle_code=aisle, shelves_count=3, bins_per_shelf=2,
            )
        )
    return nodes


# ---------------------------------------------------------------------------
# Demand mix — 2 trending-up, 2 declining-demand, 1 stable-demand
# ---------------------------------------------------------------------------
# (prior_qty, current_qty) chosen well past the LLM prompt's advisory
# thresholds (classify_agent.py): >20% delta reads as a trend, <5 total units
# reads as stable — so each split is unambiguous regardless of exact LLM
# phrasing. Split across several shipped orders per SKU/window so the history
# looks like real activity, not one suspicious lump.


class SeedProduct:
    def __init__(
        self,
        sku: str,
        name: str,
        category: str,
        unit_cost: float,
        expected_trend: str,
        prior_splits: list[tuple[float, int]],
        current_splits: list[tuple[float, int]],
        placement_node: str,
        placement_reason: str,
    ) -> None:
        self.sku = sku
        self.name = name
        self.category = category
        self.unit_cost = unit_cost
        self.expected_trend = expected_trend
        # (days_ago, quantity) pairs — days_ago must land inside the right window.
        self.prior_splits = prior_splits
        self.current_splits = current_splits
        self.placement_node = placement_node
        self.placement_reason = placement_reason


SEED_PRODUCTS = [
    SeedProduct(
        sku="ANT-9001",
        name="Heavy-Duty Shipping Tape (6-Pack)",
        category="Packaging",
        unit_cost=14.50,
        expected_trend="trending-up",
        prior_splits=[],
        current_splits=[(3, 14), (9, 12), (18, 12)],
        placement_node="Rack A1",
        placement_reason="farthest node from Shipping/Packing — trending-up demand-bias (1.5x) "
        "means a closer location will always outrank it",
    ),
    SeedProduct(
        sku="ANT-9002",
        name="Bluetooth Barcode Scanner",
        category="Electronics",
        unit_cost=89.00,
        expected_trend="trending-up",
        prior_splits=[(45, 3)],
        current_splits=[(4, 16), (12, 14), (22, 12)],
        placement_node="Rack A2",
        placement_reason="second-farthest node from Shipping/Packing — same mis-slot logic as ANT-9001",
    ),
    SeedProduct(
        sku="ANT-9003",
        name="Legacy VGA Adapter",
        category="Electronics",
        unit_cost=6.25,
        expected_trend="declining-demand",
        prior_splits=[(35, 20), (48, 15), (55, 10)],
        current_splits=[],
        placement_node="Pallet 4",
        placement_reason="near-dispatch pallet — declining-demand bias (-0.8) flips the ranking, "
        "so the closest bin becomes the worst one",
    ),
    SeedProduct(
        sku="ANT-9004",
        name="Fax Machine Toner Cartridge",
        category="Office Supplies",
        unit_cost=32.00,
        expected_trend="declining-demand",
        prior_splits=[(38, 18), (52, 12)],
        current_splits=[(11, 2)],
        placement_node="Pallet 6",
        placement_reason="near-dispatch pallet — same mis-slot logic as ANT-9003",
    ),
    SeedProduct(
        sku="ANT-9005",
        name="Standard Packing Peanuts (5kg)",
        category="Packaging",
        unit_cost=11.00,
        expected_trend="stable-demand",
        prior_splits=[(40, 10), (50, 10)],
        current_splits=[(6, 11), (20, 11)],
        placement_node="Pallet 5",
        placement_reason="the single closest node to Shipping/Packing in this layout — objectively "
        "rank #1 regardless of demand bias, so this SKU should come back well-placed",
    ),
]


async def main() -> int:
    async with AsyncSessionLocal() as db:
        rule("TENANT + USER")
        user_service = UserService(db)
        setup = await user_service.setup_test_tenant()
        tenant_guid: uuid.UUID = setup["tenant"].guid
        user_guid: uuid.UUID = setup["user"].guid
        access_token: str = setup["access_token"]
        print(f"  tenant_guid = {tenant_guid}")
        print(f"  user_guid   = {user_guid}")
        print(f"  user email  = {setup['user'].email}")

        rule("WAREHOUSE + FLOOR")
        warehouse = await WarehouseService(db).create(
            WarehouseCreate(name="Ant WMS Demo Warehouse", address="1 Demo Way"),
            tenant_guid,
        )
        floor = await WhFloorService(db).create(
            WhFloorCreate(wh_guid=warehouse.guid, floor_code="F1", grid_width=60, grid_height=40),
            tenant_guid,
        )
        print(f"  warehouse_guid = {warehouse.guid}")
        print(f"  floor_guid     = {floor.guid}")

        rule("LAYOUT — I-Shaped Flow (Through-Flow)")
        layout_nodes = await WhLayoutNodeService(db).sync_layout_nodes(
            floor_guid=floor.guid,
            warehouse_guid=warehouse.guid,
            tenant_guid=tenant_guid,
            payload=WhLayoutNodeSync(
                floor_guid=floor.guid, warehouse_guid=warehouse.guid, nodes=build_i_shaped_layout()
            ),
        )
        nodes_by_name = {n.name: n for n in layout_nodes}
        print(f"  {len(layout_nodes)} nodes synced (3 zones, 6 racks, 6 pallets, 4 shelves)")

        # One location per named placement node — pallets have exactly one
        # (shelves_count=1, bins_per_shelf=1); racks have 12, any is "far enough".
        location_by_node_name: dict[str, WhLayoutNodeLocation] = {}
        for name in {p.placement_node for p in SEED_PRODUCTS}:
            node = nodes_by_name[name]
            result = await db.execute(
                select(WhLayoutNodeLocation)
                .where(WhLayoutNodeLocation.layout_node_guid == node.guid)
                .order_by(WhLayoutNodeLocation.running_number)
                .limit(1)
            )
            location = result.scalar_one()
            location_by_node_name[name] = location
            print(f"  {name:10s} -> location {location.location_code} ({location.guid})")

        rule("SUPPLIER")
        supplier = await EntityHdrService(db).create(
            EntityHdrCreate(entity_type="SUPPLIER", name="Demo Wholesale Supply Co."),
            tenant_guid,
        )
        print(f"  supplier_guid = {supplier.guid}")

        rule("PRODUCTS")
        product_service = ProductService(db)
        products: dict[str, Product] = {}
        for sp in SEED_PRODUCTS:
            product = await product_service.create(
                ProductCreate(
                    sku=sp.sku,
                    name=sp.name,
                    category=sp.category,
                    unit_cost=sp.unit_cost,
                    reorder_point=10,
                ),
                tenant_guid,
            )
            products[sp.sku] = product
            print(f"  {sp.sku}  {sp.name}  ({sp.expected_trend} expected)")

        rule("PURCHASE ORDER (DRAFT -> line items -> FINAL)")
        po_service = PurchaseOrderService(db)
        po_item_service = PurchaseOrderItemService(db)
        purchase_order = await po_service.create(
            PurchaseOrderCreate(supplier_entity_guid=supplier.guid, warehouse_guid=warehouse.guid),
            tenant_guid,
        )
        # Order comfortably more than we'll receive, so the GRN below is a
        # clean partial receipt (still "matched", not a variance) — this
        # script isn't trying to demo PO/GRN matching, just get stock on hand.
        receive_qty = {sp.sku: 60 for sp in SEED_PRODUCTS}
        for sp in SEED_PRODUCTS:
            await po_item_service.create(
                PurchaseOrderItemCreate(
                    po_guid=purchase_order.guid,
                    product_guid=products[sp.sku].guid,
                    quantity_ordered=receive_qty[sp.sku] + 20,
                ),
                tenant_guid,
            )
        purchase_order = await po_service.finalize(purchase_order.guid, tenant_guid)
        print(f"  {purchase_order.po_number}  FINAL, {len(SEED_PRODUCTS)} lines")

        rule("GRN (linked to PO, finalized -> Inventory + PutawayTask)")
        grn_service = GrnService(db)
        grn_item_service = GrnItemService(db)
        grn = await grn_service.create(
            GrnCreate(warehouse_guid=warehouse.guid, po_guid=purchase_order.guid),
            tenant_guid,
        )
        for sp in SEED_PRODUCTS:
            await grn_item_service.create(
                GrnItemCreate(
                    grn_guid=grn.guid,
                    product_guid=products[sp.sku].guid,
                    quantity_received=receive_qty[sp.sku],
                    batch_number=f"LOT-SEED-{sp.sku}",
                    # Pre-targeting the location here is what makes
                    # create_downstream_records() hand back the PutawayTask
                    # already "allocated" instead of "pending" — no AI
                    # suggestion call needed for seed data.
                    target_location_guid=location_by_node_name[sp.placement_node].guid,
                ),
                tenant_guid,
            )
        grn = await grn_service.finalize(grn.guid, tenant_guid)
        print(f"  {grn.grn_number}  FINAL, matched against {purchase_order.po_number}")

        rule("CONFIRM PLACEMENT (putaway -> stored, Inventory located)")
        putaway_service = PutawayTaskService(db)
        result = await db.execute(
            select(PutawayTask).where(PutawayTask.tenant_guid == tenant_guid)
        )
        tasks = result.scalars().all()
        for task in tasks:
            await putaway_service.confirm_placement(
                task_guid=task.guid, tenant_guid=tenant_guid, current_user_guid=user_guid
            )
        print(f"  {len(tasks)} putaway tasks confirmed and stored")

        rule("BACKDATE last_movement_date for the declining-demand SKUs")
        # Aging alone crosses compute_priority()'s aging_days > 90 branch
        # (warehouse_optimization_service.py) regardless of score_gap, so the
        # demo line isn't just "the math says move it" but "this hasn't
        # moved in months, and now the trend confirms it should".
        for sp in SEED_PRODUCTS:
            if sp.expected_trend != "declining-demand":
                continue
            result = await db.execute(
                select(Inventory).where(
                    Inventory.tenant_guid == tenant_guid,
                    Inventory.product_guid == products[sp.sku].guid,
                )
            )
            inventory = result.scalar_one()
            inventory.last_movement_date = days_ago(120)
        await db.commit()
        print("  done")

        rule("ORDER HISTORY (60 days, status=shipped)")
        order_counter = 0
        for sp in SEED_PRODUCTS:
            for age_days, qty in sp.prior_splits + sp.current_splits:
                order_counter += 1
                order = Order(
                    tenant_guid=tenant_guid,
                    warehouse_guid=warehouse.guid,
                    order_number=f"SEED-{order_counter:04d}",
                    channel="seed-demo",
                    status="shipped",
                    order_date=days_ago(age_days),
                )
                db.add(order)
                await db.flush()
                db.add(
                    OrderItem(
                        tenant_guid=tenant_guid,
                        order_guid=order.guid,
                        product_guid=products[sp.sku].guid,
                        quantity_requested=qty,
                        quantity_picked=qty,
                    )
                )
        await db.commit()
        print(f"  {order_counter} shipped orders across 5 SKUs")

        rule("SUMMARY")
        for sp in SEED_PRODUCTS:
            prior_total = sum(q for _, q in sp.prior_splits)
            current_total = sum(q for _, q in sp.current_splits)
            print(
                f"  {sp.sku}  prior={prior_total:>3}  current={current_total:>3}  "
                f"-> expect {sp.expected_trend:18s} @ {sp.placement_node}"
            )
            print(f"           {sp.placement_reason}")

        rule("NEXT STEPS")
        print("  1. In the browser console on the app, run:")
        print(f"       localStorage.setItem('ant_wms_token', '{access_token}'); location.reload()")
        print("  2. Run the Market Trend Analyst cycle for real — it needs to write the")
        print("     DataHub lineage edge itself; this script does not fake it.")
        print("  3. Run the Warehouse Optimization Agent cycle — expect 4 shuffle tasks")
        print("     (ANT-9001, ANT-9002, ANT-9003, ANT-9004) and ANT-9005 reported well-placed.")
        print("  4. Upload the two messy CSVs (documentation/test-data/) into this same")
        print("     tenant for the Part 1 pain-point beat — SKUs don't collide (WDG- vs ANT-9).")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
