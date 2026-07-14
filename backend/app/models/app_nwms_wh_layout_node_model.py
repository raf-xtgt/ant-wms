import uuid
from datetime import datetime
from sqlalchemy import String, BigInteger, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class WhLayoutNode(Base):
    """Maps to app_nwms_wh_layout_node in schema.sql."""

    __tablename__ = "app_nwms_wh_layout_node"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    warehouse_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_warehouse.guid", ondelete="CASCADE"), nullable=False
    )
    floor_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_wh_floor.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    running_number: Mapped[str | None] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    x: Mapped[int] = mapped_column(BigInteger, nullable=False)
    y: Mapped[int] = mapped_column(BigInteger, nullable=False)
    w: Mapped[int] = mapped_column(BigInteger, nullable=False)
    h: Mapped[int] = mapped_column(BigInteger, nullable=False)
    row_code: Mapped[str | None] = mapped_column(String(50))
    aisle_code: Mapped[str | None] = mapped_column(String(50))
    shelves_count: Mapped[int | None] = mapped_column(BigInteger)
    bins_per_shelf: Mapped[int | None] = mapped_column(BigInteger)
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )
    updated_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    floor: Mapped["WhFloor"] = relationship(back_populates="layout_nodes")
    locations: Mapped[list["WhLayoutNodeLocation"]] = relationship(
        back_populates="layout_node", cascade="all, delete-orphan"
    )
