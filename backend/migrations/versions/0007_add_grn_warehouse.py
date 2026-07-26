"""Add warehouse_guid to GRN

Revision ID: 0007_grn_warehouse
Revises: 0006_import_warehouse
Create Date: 2026-07-26 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0007_grn_warehouse"
down_revision: Union[str, Sequence[str], None] = "0006_import_warehouse"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "app_nwms_grn",
        sa.Column("warehouse_guid", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_grn_warehouse",
        "app_nwms_grn",
        "app_nwms_warehouse",
        ["warehouse_guid"],
        ["guid"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("fk_grn_warehouse", "app_nwms_grn", type_="foreignkey")
    op.drop_column("app_nwms_grn", "warehouse_guid")
