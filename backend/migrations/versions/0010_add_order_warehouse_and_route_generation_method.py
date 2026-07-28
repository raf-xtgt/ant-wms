"""Add warehouse_guid + order_number uniqueness to orders, generation_method to picking routes

Revision ID: 0010_order_fulfillment
Revises: 0009_grn_import_job
Create Date: 2026-07-28 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0010_order_fulfillment"
down_revision: Union[str, Sequence[str], None] = "0009_grn_import_job"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Nullable at the DB level so existing orders survive; required on OrderCreate.
    op.add_column(
        "app_nwms_order",
        sa.Column("warehouse_guid", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_order_warehouse",
        "app_nwms_order",
        "app_nwms_warehouse",
        ["warehouse_guid"],
        ["guid"],
        ondelete="CASCADE",
    )

    # order_number is server-generated per tenant — the auto-numbering relies on
    # this uniqueness. Idempotent: the index already exists on databases built
    # from schema.sql section 4.
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_order_number_tenant "
        "ON app_nwms_order (tenant_guid, order_number)"
    )

    op.add_column(
        "app_nwms_picking_route",
        sa.Column(
            "generation_method",
            sa.String(length=50),
            nullable=False,
            server_default="deterministic",
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("app_nwms_picking_route", "generation_method")
    op.execute("DROP INDEX IF EXISTS idx_order_number_tenant")
    op.drop_constraint("fk_order_warehouse", "app_nwms_order", type_="foreignkey")
    op.drop_column("app_nwms_order", "warehouse_guid")
