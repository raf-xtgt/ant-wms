import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class UserTenantLink(Base):
    """Maps to app_nwms_user_tenant_link in schema.sql.

    Represents the many-to-many membership between users and tenants,
    with a per-membership role (owner, manager, picker, viewer).
    """

    __tablename__ = "app_nwms_user_tenant_link"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_user.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(50), default="viewer", nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="active", nullable=False)
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    user: Mapped["User"] = relationship(back_populates="tenant_links")
    tenant: Mapped["Tenant"] = relationship(back_populates="user_links")
