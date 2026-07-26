"""Add warehouse_guid to data import job

Revision ID: 0006_import_warehouse
Revises: 0005_putaway_inventory_link
Create Date: 2026-07-26 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0006_import_warehouse"
down_revision: Union[str, Sequence[str], None] = "0005_putaway_inventory_link"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "app_nwms_data_import_job",
        sa.Column("warehouse_guid", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_data_import_job_warehouse",
        "app_nwms_data_import_job",
        "app_nwms_warehouse",
        ["warehouse_guid"],
        ["guid"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("fk_data_import_job_warehouse", "app_nwms_data_import_job", type_="foreignkey")
    op.drop_column("app_nwms_data_import_job", "warehouse_guid")
