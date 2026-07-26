"""Add putaway task table

Revision ID: 0003_putaway_task
Revises: 0002_domains
Create Date: 2026-07-26 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0003_putaway_task"
down_revision: Union[str, Sequence[str], None] = "0002_domains"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    # app_nwms_putaway_task
    op.create_table(
        "app_nwms_putaway_task",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("warehouse_guid", sa.Uuid(), nullable=False),
        sa.Column("product_guid", sa.Uuid(), nullable=False),
        sa.Column("batch_guid", sa.Uuid(), nullable=True),
        sa.Column("source", sa.String(length=50), nullable=False),
        sa.Column("source_guid", sa.Uuid(), nullable=True),
        sa.Column("quantity", sa.BigInteger(), nullable=False),
        sa.Column("suggested_location_guid", sa.Uuid(), nullable=True),
        sa.Column("confirmed_location_guid", sa.Uuid(), nullable=True),
        sa.Column("ai_confidence", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("ai_allocation_rationale", sa.Text(), nullable=True),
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
            ["suggested_location_guid"], ["app_nwms_wh_layout_node_location.guid"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["confirmed_location_guid"], ["app_nwms_wh_layout_node_location.guid"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["assigned_user_guid"], ["app_nwms_user.guid"], ondelete="SET NULL"),
        sa.CheckConstraint("quantity > 0", name="ck_putaway_task_qty_positive"),
    )
    op.create_index("idx_putaway_task_warehouse", "app_nwms_putaway_task", ["warehouse_guid"])
    op.create_index("idx_putaway_task_status", "app_nwms_putaway_task", ["status"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("app_nwms_putaway_task")
