"""Add inventory_guid link to putaway task

Revision ID: 0005_putaway_inventory_link
Revises: 0004_import_storage_path
Create Date: 2026-07-26 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0005_putaway_inventory_link"
down_revision: Union[str, Sequence[str], None] = "0004_import_storage_path"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "app_nwms_putaway_task",
        sa.Column("inventory_guid", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_putaway_task_inventory",
        "app_nwms_putaway_task",
        "app_nwms_inventory",
        ["inventory_guid"],
        ["guid"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("fk_putaway_task_inventory", "app_nwms_putaway_task", type_="foreignkey")
    op.drop_column("app_nwms_putaway_task", "inventory_guid")
