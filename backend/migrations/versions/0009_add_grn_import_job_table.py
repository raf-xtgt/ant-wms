"""Add app_nwms_grn_import_job table

Revision ID: 0009_grn_import_job
Revises: 0008_grn_doc_status
Create Date: 2026-07-27 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "0009_grn_import_job"
down_revision: Union[str, Sequence[str], None] = "0008_grn_doc_status"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "app_nwms_grn_import_job",
        sa.Column("guid", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=True),
        sa.Column("warehouse_guid", sa.Uuid(), nullable=False),
        sa.Column("grn_guid", sa.Uuid(), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("storage_path", sa.String(length=500), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="uploaded"),
        sa.Column("mapping_json", postgresql.JSONB(), nullable=True),
        sa.Column("validation_findings", postgresql.JSONB(), nullable=True),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()")),
        sa.Column("updated_date", sa.DateTime(), server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by"], ["app_nwms_user.guid"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["warehouse_guid"], ["app_nwms_warehouse.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["grn_guid"], ["app_nwms_grn.guid"], ondelete="SET NULL"),
    )
    op.create_index("idx_grn_import_tenant", "app_nwms_grn_import_job", ["tenant_guid"])
    op.create_index("idx_grn_import_warehouse", "app_nwms_grn_import_job", ["warehouse_guid"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("idx_grn_import_warehouse", table_name="app_nwms_grn_import_job")
    op.drop_index("idx_grn_import_tenant", table_name="app_nwms_grn_import_job")
    op.drop_table("app_nwms_grn_import_job")
