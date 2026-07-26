"""Add storage_path to data import job

Revision ID: 0004_import_storage_path
Revises: 0003_putaway_task
Create Date: 2026-07-26 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0004_import_storage_path"
down_revision: Union[str, Sequence[str], None] = "0003_putaway_task"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "app_nwms_data_import_job",
        sa.Column("storage_path", sa.String(length=500), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("app_nwms_data_import_job", "storage_path")
