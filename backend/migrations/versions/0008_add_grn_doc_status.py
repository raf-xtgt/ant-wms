"""Add doc_status to GRN

The tenant-scoped unique constraint on (tenant_guid, grn_number) that the new
server-side auto-numbering depends on already exists — 0002 creates it as
idx_grn_number_tenant — so this revision only adds the lifecycle column.


Revision ID: 0008_grn_doc_status
Revises: 0007_grn_warehouse
Create Date: 2026-07-27 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0008_grn_doc_status"
down_revision: Union[str, Sequence[str], None] = "0007_grn_warehouse"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "app_nwms_grn",
        sa.Column(
            "doc_status",
            sa.String(length=50),
            nullable=False,
            server_default="DRAFT",
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("app_nwms_grn", "doc_status")
