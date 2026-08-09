from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import engine
from app.routers import health, auth, tenants
from app.routers import app_nwms_warehouse_router
from app.routers import app_nwms_wh_floor_router
from app.routers import app_nwms_wh_layout_node_router
from app.routers import app_nwms_wh_layout_node_location_router
from app.routers import app_nwms_product_router
from app.routers import app_nwms_inventory_batch_router
from app.routers import app_nwms_inventory_router
from app.routers import app_nwms_grn_router
from app.routers import app_nwms_grn_item_router
from app.routers import app_nwms_putaway_task_router
from app.routers import app_nwms_order_router
from app.routers import app_nwms_order_item_router
from app.routers import app_nwms_picking_route_router
from app.routers import app_nwms_picking_step_router
from app.routers import app_nwms_entity_hdr_router
from app.routers import app_nwms_purchase_order_router
from app.routers import app_nwms_purchase_order_item_router
from app.routers import app_nwms_data_import_job_router
from app.routers import app_nwms_grn_import_job_router
from app.routers import app_nwms_shuffle_task_router
from app.routers import app_nwms_agents_router
from app.routers import app_nwms_audit_trail_router
from app.routers import app_nwms_dashboard_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    # App startup: verify connectivity or log status
    yield
    # App shutdown: dispose connection pool
    await engine.dispose()

def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
        lifespan=lifespan
    )

    # Middleware settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=settings.allow_credentials,
        allow_methods=settings.allowed_methods,
        allow_headers=settings.allowed_headers,
    )
    url_prefix = "/api/nwms"
    # Register API Routers
    app.include_router(health.router, prefix=url_prefix, tags=["system"])
    app.include_router(auth.router, prefix="/auth", tags=["auth"])
    app.include_router(tenants.router, prefix="/tenants", tags=["tenants"])

    # Domain 2: Warehouse Floor & Layout
    app.include_router(app_nwms_warehouse_router.router, prefix=url_prefix, tags=["warehouses"])
    app.include_router(app_nwms_wh_floor_router.router, prefix=url_prefix, tags=["warehouse-floors"])
    app.include_router(app_nwms_wh_layout_node_router.router, prefix=url_prefix, tags=["warehouse-layout-nodes"])
    app.include_router(app_nwms_wh_layout_node_location_router.router, prefix=url_prefix, tags=["warehouse-layout-node-locations"])

    # Domain 3: Products & Inventory
    app.include_router(app_nwms_product_router.router, prefix=url_prefix, tags=["products"])
    app.include_router(app_nwms_inventory_batch_router.router, prefix=url_prefix, tags=["inventory-batches"])
    app.include_router(app_nwms_inventory_router.router, prefix=url_prefix, tags=["inventory"])

    # Domain 4: Goods Allocation
    app.include_router(app_nwms_grn_router.router, prefix=url_prefix, tags=["goods-received-notes"])
    app.include_router(app_nwms_grn_item_router.router, prefix=url_prefix, tags=["grn-items"])
    app.include_router(app_nwms_putaway_task_router.router, prefix=url_prefix, tags=["putaway-tasks"])

    # Domain 5: Order Fulfillment
    app.include_router(app_nwms_order_router.router, prefix=url_prefix, tags=["orders"])
    app.include_router(app_nwms_order_item_router.router, prefix=url_prefix, tags=["order-items"])
    app.include_router(app_nwms_picking_route_router.router, prefix=url_prefix, tags=["picking-routes"])
    app.include_router(app_nwms_picking_step_router.router, prefix=url_prefix, tags=["picking-steps"])

    # Domain 7: Procurement & Trading Partners
    app.include_router(app_nwms_entity_hdr_router.router, prefix=url_prefix, tags=["entities"])
    app.include_router(app_nwms_purchase_order_router.router, prefix=url_prefix, tags=["purchase-orders"])
    app.include_router(app_nwms_purchase_order_item_router.router, prefix=url_prefix, tags=["purchase-order-items"])

    # Domain 6: Agent Activity
    app.include_router(app_nwms_data_import_job_router.router, prefix=url_prefix, tags=["data-import-jobs"])
    app.include_router(app_nwms_grn_import_job_router.router, prefix=url_prefix, tags=["grn-import-jobs"])
    app.include_router(app_nwms_shuffle_task_router.router, prefix=url_prefix, tags=["shuffle-tasks"])

    # Agent on-demand triggers
    app.include_router(app_nwms_agents_router.router, prefix=url_prefix, tags=["agents"])

    # In-app SKU journey view (reads across all domains above, no new table)
    app.include_router(app_nwms_audit_trail_router.router, prefix=url_prefix, tags=["audit-trail"])

    # Landing-page overview (aggregates across all domains above, no new table)
    app.include_router(app_nwms_dashboard_router.router, prefix=url_prefix, tags=["dashboard"])

    return app

app = create_app()
