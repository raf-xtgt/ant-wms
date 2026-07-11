import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    """Maps to app_nwms_user in schema.sql.

    This is the core identity table. Users can belong to multiple tenants
    via the UserTenantLink association table.
    The hashed_password column is an app-level addition for local auth
    (not present in the canonical DDL which delegates auth externally).
    """

    __tablename__ = "app_nwms_user"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(50), index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="active", nullable=False)
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Many-to-many tenant memberships
    tenant_links: Mapped[list["UserTenantLink"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
