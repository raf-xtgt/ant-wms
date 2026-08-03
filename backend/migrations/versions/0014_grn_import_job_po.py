"""Add po_guid to app_nwms_grn_import_job (PRD FR-3.13, agent_specifications.md §9)

Revision ID: 0014_grn_import_job_po
Revises: 0013_order_buyer_entity
Create Date: 2026-08-03 00:00:00.000000

Hand-written for the same reason as 0013: this sandbox has no network route to
the Supabase host `alembic revision --autogenerate` needs to connect to and diff
against. The change is a single nullable FK column, so it's written directly
against app_nwms_grn_import_job_model.py rather than deferred.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0014_grn_import_job_po"
down_revision: Union[str, Sequence[str], None] = "0013_order_buyer_entity"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "app_nwms_grn_import_job",
        sa.Column("po_guid", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_grn_import_job_po",
        "app_nwms_grn_import_job",
        "app_nwms_purchase_order",
        ["po_guid"],
        ["guid"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        "fk_grn_import_job_po", "app_nwms_grn_import_job", type_="foreignkey"
    )
    op.drop_column("app_nwms_grn_import_job", "po_guid")
