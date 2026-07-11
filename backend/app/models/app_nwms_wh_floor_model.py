import uuid
from datetime import datetime
from sqlalchemy import String, BigInteger, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class WhFloor(Base):
    """Maps to app_nwms_wh_floor in schema.sql."""

    __tablename__ = "app_nwms_wh_floor"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    wh_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_warehouse.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    floor_code: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="active", nullable=False)
    grid_width: Mapped[int] = mapped_column(BigInteger, default=60, nullable=False)
    grid_height: Mapped[int] = mapped_column(BigInteger, default=40, nullable=False)
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    warehouse: Mapped["Warehouse"] = relationship(back_populates="floors")
    layout_nodes: Mapped[list["WhLayoutNode"]] = relationship(back_populates="floor", cascade="all, delete-orphan")
