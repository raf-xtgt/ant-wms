"""ORM models — import all models here so Alembic can discover them."""

from app.database import Base
from app.models.user import User
from app.models.tenant import Tenant
from app.models.user_tenant_link import UserTenantLink

# Domain 2: Warehouse Floor & Layout
from app.models.app_nwms_warehouse_model import Warehouse
from app.models.app_nwms_wh_floor_model import WhFloor
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation

# Domain 3: Products & Inventory
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_inventory_batch_model import InventoryBatch
from app.models.app_nwms_inventory_model import Inventory

# Domain 4: Goods Allocation
from app.models.app_nwms_grn_model import Grn
from app.models.app_nwms_grn_item_model import GrnItem
from app.models.app_nwms_putaway_task_model import PutawayTask

# Domain 5: Order Fulfillment
from app.models.app_nwms_order_model import Order
from app.models.app_nwms_order_item_model import OrderItem
from app.models.app_nwms_picking_route_model import PickingRoute
from app.models.app_nwms_picking_step_model import PickingStep

# Domain 7: Procurement & Trading Partners
from app.models.app_nwms_entity_hdr_model import EntityHdr
from app.models.app_nwms_purchase_order_model import PurchaseOrder
from app.models.app_nwms_purchase_order_item_model import PurchaseOrderItem

# Domain 6: Agent Activity
from app.models.app_nwms_data_import_job_model import DataImportJob
from app.models.app_nwms_grn_import_job_model import GrnImportJob
from app.models.app_nwms_shuffle_task_model import ShuffleTask

__all__ = [
    "Base",
    "User",
    "Tenant",
    "UserTenantLink",
    "Warehouse",
    "WhFloor",
    "WhLayoutNode",
    "WhLayoutNodeLocation",
    "Product",
    "InventoryBatch",
    "Inventory",
    "Grn",
    "GrnItem",
    "PutawayTask",
    "Order",
    "OrderItem",
    "PickingRoute",
    "PickingStep",
    "EntityHdr",
    "PurchaseOrder",
    "PurchaseOrderItem",
    "DataImportJob",
    "GrnImportJob",
    "ShuffleTask",
]
