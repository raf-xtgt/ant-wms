import uuid
from datetime import datetime
from sqlalchemy import String, Text, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Warehouse(Base):
    """Maps to app_nwms_warehouse in schema.sql."""

    __tablename__ = "app_nwms_warehouse"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(50), default="active", nullable=False)
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    floors: Mapped[list["WhFloor"]] = relationship(back_populates="warehouse", cascade="all, delete-orphan")
