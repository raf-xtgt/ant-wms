"""Initial identity schema matching schema.sql (app_nwms_user, app_nwms_tenant, app_nwms_user_tenant_link)

Revision ID: 0001_identity
Revises:
Create Date: 2026-07-11 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0001_identity"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # app_nwms_user
    op.create_table(
        "app_nwms_user",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="active"),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.UniqueConstraint("email"),
    )
    op.create_index("idx_app_nwms_user_email", "app_nwms_user", ["email"])
    op.create_index("idx_app_nwms_user_phone", "app_nwms_user", ["phone"])
    op.create_index("idx_app_nwms_user_status", "app_nwms_user", ["status"])
    op.create_index("idx_app_nwms_user_created_date", "app_nwms_user", ["created_date"])

    # app_nwms_tenant
    op.create_table(
        "app_nwms_tenant",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("domain_name", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="active"),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.UniqueConstraint("code"),
    )
    op.create_index("idx_app_nwms_tenant_status", "app_nwms_tenant", ["status"])

    # app_nwms_user_tenant_link
    op.create_table(
        "app_nwms_user_tenant_link",
        sa.Column("guid", sa.Uuid(), nullable=False),
        sa.Column("user_guid", sa.Uuid(), nullable=False),
        sa.Column("tenant_guid", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=50), nullable=False, server_default="viewer"),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="active"),
        sa.Column("created_date", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.PrimaryKeyConstraint("guid"),
        sa.ForeignKeyConstraint(["user_guid"], ["app_nwms_user.guid"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_guid"], ["app_nwms_tenant.guid"], ondelete="CASCADE"),
    )
    op.create_index("idx_user_tenant_link_user", "app_nwms_user_tenant_link", ["user_guid"])
    op.create_index("idx_user_tenant_link_tenant", "app_nwms_user_tenant_link", ["tenant_guid"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("app_nwms_user_tenant_link")
    op.drop_table("app_nwms_tenant")
    op.drop_table("app_nwms_user")
