"""Add warehouse, floor, layout, product, inventory, GRN, order, fulfillment, and agent tables

Revision ID: 0002_domains
Revises: 0001_identity
Create Date: 2026-07-11 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


# revision identifiers, used by Alembic.
revision: str = "0002_domains"
down_revision: Union[str, Sequence[str], None] = "0001_identity"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    # =========================================================================
    # Domain 2: Warehouse Floor & Layout
    # =========================================================================

    # app_nwms_warehouse
    op.create_table(
        "app_nwms_warehouse",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="active"),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
    )
    op.create_index("idx_warehouse_tenant", "app_nwms_warehouse", ["tenant_guid"])

    # app_nwms_wh_floor
    op.create_table(
        "app_nwms_wh_floor",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("wh_guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("floor_code", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="active"),
        sa.Column("grid_width", sa.BigInteger(), nullable=False, server_default="60"),
        sa.Column("grid_height", sa.BigInteger(), nullable=False, server_default="40"),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["wh_guid"], ["app_nwms_warehouse.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
    )
    op.create_index("idx_wh_floor_warehouse", "app_nwms_wh_floor", ["wh_guid"])
    op.create_unique_constraint("idx_wh_floor_code", "app_nwms_wh_floor", ["wh_guid", "floor_code"])

    # app_nwms_wh_layout_node
    op.create_table(
        "app_nwms_wh_layout_node",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("warehouse_guid", sa.Uuid(), nullable=False),
        sa.Column("floor_guid", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(length=50), nullable=False),
        sa.Column("type", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("x", sa.BigInteger(), nullable=False),
        sa.Column("y", sa.BigInteger(), nullable=False),
        sa.Column("w", sa.BigInteger(), nullable=False),
        sa.Column("h", sa.BigInteger(), nullable=False),
        sa.Column("row_code", sa.String(length=50), nullable=True),
        sa.Column("aisle_code", sa.String(length=50), nullable=True),
        sa.Column("shelves_count", sa.BigInteger(), nullable=True),
        sa.Column("bins_per_shelf", sa.BigInteger(), nullable=True),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.Column("updated_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["warehouse_guid"], ["app_nwms_warehouse.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["floor_guid"], ["app_nwms_wh_floor.guid"], ondelete="CASCADE"),
    )
    op.create_index("idx_layout_node_floor", "app_nwms_wh_layout_node", ["floor_guid"])

    # app_nwms_wh_layout_node_location
    op.create_table(
        "app_nwms_wh_layout_node_location",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("layout_node_guid", sa.Uuid(), nullable=False),
        sa.Column("location_code", sa.String(length=100), nullable=False),
        sa.Column("row_code", sa.String(length=50), nullable=False),
        sa.Column("aisle_code", sa.String(length=50), nullable=False),
        sa.Column("shelf_number", sa.BigInteger(), nullable=False),
        sa.Column("bin_number", sa.BigInteger(), nullable=False),
        sa.Column("qr_code_token", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="active"),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["layout_node_guid"], ["app_nwms_wh_layout_node.guid"], ondelete="CASCADE"),
        sa.UniqueConstraint("qr_code_token"),
    )
    op.create_unique_constraint(
        "idx_location_code_tenant", "app_nwms_wh_layout_node_location", ["tenant_guid", "location_code"]
    )
    op.create_index("idx_location_node", "app_nwms_wh_layout_node_location", ["layout_node_guid"])

    # =========================================================================
    # Domain 3: Products & Inventory
    # =========================================================================

    # app_nwms_product
    op.create_table(
        "app_nwms_product",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("sku", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("unit_cost", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0.00"),
        sa.Column("category", sa.String(length=255), nullable=True),
        sa.Column("reorder_point", sa.BigInteger(), nullable=False, server_default="10"),
        sa.Column("demand_classification", sa.String(length=50), nullable=False, server_default="stable-demand"),
        sa.Column("demand_rationale", sa.Text(), nullable=True),
        sa.Column("last_analysis_date", sa.DateTime(), nullable=True),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
    )
    op.create_unique_constraint("idx_product_sku_tenant", "app_nwms_product", ["tenant_guid", "sku"])

    # app_nwms_inventory_batch
    op.create_table(
        "app_nwms_inventory_batch",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("product_guid", sa.Uuid(), nullable=False),
        sa.Column("batch_number", sa.String(length=100), nullable=False),
        sa.Column("expiration_date", sa.DateTime(), nullable=True),
        sa.Column("manufactured_date", sa.DateTime(), nullable=True),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_guid"], ["app_nwms_product.guid"], ondelete="CASCADE"),
    )
    op.create_unique_constraint(
        "idx_batch_number_tenant", "app_nwms_inventory_batch", ["tenant_guid", "batch_number"]
    )

    # app_nwms_inventory
    op.create_table(
        "app_nwms_inventory",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("product_guid", sa.Uuid(), nullable=False),
        sa.Column("batch_guid", sa.Uuid(), nullable=True),
        sa.Column("layout_node_location_guid", sa.Uuid(), nullable=True),
        sa.Column("quantity_on_hand", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("last_movement_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_guid"], ["app_nwms_product.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["batch_guid"], ["app_nwms_inventory_batch.guid"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["layout_node_location_guid"], ["app_nwms_wh_layout_node_location.guid"], ondelete="SET NULL"
        ),
        sa.CheckConstraint("quantity_on_hand >= 0", name="ck_inventory_qty_non_negative"),
    )
    op.create_index("idx_inventory_location", "app_nwms_inventory", ["layout_node_location_guid"])
    op.create_index("idx_inventory_product", "app_nwms_inventory", ["product_guid"])

    # =========================================================================
    # Domain 4: Goods Allocation
    # =========================================================================

    # app_nwms_grn
    op.create_table(
        "app_nwms_grn",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("grn_number", sa.String(length=100), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="uploaded"),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by"], ["app_nwms_user.guid"], ondelete="SET NULL"),
    )
    op.create_unique_constraint("idx_grn_number_tenant", "app_nwms_grn", ["tenant_guid", "grn_number"])

    # app_nwms_grn_item
    op.create_table(
        "app_nwms_grn_item",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("grn_guid", sa.Uuid(), nullable=False),
        sa.Column("product_guid", sa.Uuid(), nullable=False),
        sa.Column("batch_number", sa.String(length=100), nullable=True),
        sa.Column("expiration_date", sa.DateTime(), nullable=True),
        sa.Column("quantity_received", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("quantity_stored", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("target_location_guid", sa.Uuid(), nullable=True),
        sa.Column("ai_confidence", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("ai_allocation_rationale", sa.Text(), nullable=True),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["grn_guid"], ["app_nwms_grn.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_guid"], ["app_nwms_product.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["target_location_guid"], ["app_nwms_wh_layout_node_location.guid"], ondelete="SET NULL"
        ),
        sa.CheckConstraint("quantity_received > 0", name="ck_grn_item_qty_received_positive"),
        sa.CheckConstraint("quantity_stored >= 0", name="ck_grn_item_qty_stored_non_negative"),
    )
    op.create_index("idx_grn_item_parent", "app_nwms_grn_item", ["grn_guid"])

    # =========================================================================
    # Domain 5: Order Fulfillment
    # =========================================================================

    # app_nwms_order
    op.create_table(
        "app_nwms_order",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("order_number", sa.String(length=100), nullable=False),
        sa.Column("channel", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="pending"),
        sa.Column("order_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
    )
    op.create_unique_constraint("idx_order_number_tenant", "app_nwms_order", ["tenant_guid", "order_number"])

    # app_nwms_order_item
    op.create_table(
        "app_nwms_order_item",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("order_guid", sa.Uuid(), nullable=False),
        sa.Column("product_guid", sa.Uuid(), nullable=False),
        sa.Column("quantity_requested", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("quantity_picked", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["order_guid"], ["app_nwms_order.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_guid"], ["app_nwms_product.guid"], ondelete="CASCADE"),
        sa.CheckConstraint("quantity_requested > 0", name="ck_order_item_qty_requested_positive"),
        sa.CheckConstraint("quantity_picked >= 0", name="ck_order_item_qty_picked_non_negative"),
    )
    op.create_index("idx_order_item_parent", "app_nwms_order_item", ["order_guid"])

    # app_nwms_picking_route
    op.create_table(
        "app_nwms_picking_route",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("order_guid", sa.Uuid(), nullable=False),
        sa.Column("assigned_user_guid", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="generated"),
        sa.Column("optimized_path_json", JSONB(), nullable=True),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["order_guid"], ["app_nwms_order.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_user_guid"], ["app_nwms_user.guid"], ondelete="SET NULL"),
    )
    op.create_index("idx_picking_route_order", "app_nwms_picking_route", ["order_guid"])

    # app_nwms_picking_step
    op.create_table(
        "app_nwms_picking_step",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("route_guid", sa.Uuid(), nullable=False),
        sa.Column("step_sequence", sa.BigInteger(), nullable=False),
        sa.Column("product_guid", sa.Uuid(), nullable=False),
        sa.Column("location_guid", sa.Uuid(), nullable=False),
        sa.Column("quantity_to_pick", sa.BigInteger(), nullable=False),
        sa.Column("quantity_actually_picked", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="pending"),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["route_guid"], ["app_nwms_picking_route.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_guid"], ["app_nwms_product.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["location_guid"], ["app_nwms_wh_layout_node_location.guid"], ondelete="CASCADE"
        ),
        sa.CheckConstraint("quantity_to_pick > 0", name="ck_picking_step_qty_to_pick_positive"),
        sa.CheckConstraint("quantity_actually_picked >= 0", name="ck_picking_step_qty_picked_non_negative"),
    )
    op.create_index("idx_picking_step_route", "app_nwms_picking_step", ["route_guid"])

    # =========================================================================
    # Domain 6: Agent Activity
    # =========================================================================

    # app_nwms_data_import_job
    op.create_table(
        "app_nwms_data_import_job",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("raw_dataset_urn", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="uploaded"),
        sa.Column("mapping_json", JSONB(), nullable=True),
        sa.Column("validation_findings", JSONB(), nullable=True),
        sa.Column("generated_script_path", sa.String(length=255), nullable=True),
        sa.Column("process_urn", sa.String(length=255), nullable=True),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by"], ["app_nwms_user.guid"], ondelete="SET NULL"),
    )
    op.create_index("idx_data_import_tenant", "app_nwms_data_import_job", ["tenant_guid"])

    # app_nwms_shuffle_task
    op.create_table(
        "app_nwms_shuffle_task",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("warehouse_guid", sa.Uuid(), nullable=False),
        sa.Column("product_guid", sa.Uuid(), nullable=False),
        sa.Column("batch_guid", sa.Uuid(), nullable=True),
        sa.Column("from_location_guid", sa.Uuid(), nullable=False),
        sa.Column("to_location_guid", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("priority", sa.String(length=50), nullable=False, server_default="medium"),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="pending"),
        sa.Column("assigned_user_guid", sa.Uuid(), nullable=True),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.Column("updated_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["warehouse_guid"], ["app_nwms_warehouse.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_guid"], ["app_nwms_product.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["batch_guid"], ["app_nwms_inventory_batch.guid"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["from_location_guid"], ["app_nwms_wh_layout_node_location.guid"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["to_location_guid"], ["app_nwms_wh_layout_node_location.guid"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["assigned_user_guid"], ["app_nwms_user.guid"], ondelete="SET NULL"),
        sa.CheckConstraint("quantity > 0", name="ck_shuffle_task_qty_positive"),
    )
    op.create_index("idx_shuffle_warehouse", "app_nwms_shuffle_task", ["warehouse_guid"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("app_nwms_shuffle_task")
    op.drop_table("app_nwms_data_import_job")
    op.drop_table("app_nwms_picking_step")
    op.drop_table("app_nwms_picking_route")
    op.drop_table("app_nwms_order_item")
    op.drop_table("app_nwms_order")
    op.drop_table("app_nwms_grn_item")
    op.drop_table("app_nwms_grn")
    op.drop_table("app_nwms_inventory")
    op.drop_table("app_nwms_inventory_batch")
    op.drop_table("app_nwms_product")
    op.drop_table("app_nwms_wh_layout_node_location")
    op.drop_table("app_nwms_wh_layout_node")
    op.drop_table("app_nwms_wh_floor")
    op.drop_table("app_nwms_warehouse")
