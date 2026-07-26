import uuid
from datetime import datetime
from sqlalchemy import String, BigInteger, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class WhLayoutNodeLocation(Base):
    """Maps to app_nwms_wh_layout_node_location in schema.sql."""

    __tablename__ = "app_nwms_wh_layout_node_location"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    layout_node_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_wh_layout_node.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    location_code: Mapped[str] = mapped_column(String(100), nullable=False)
    row_code: Mapped[str] = mapped_column(String(50), nullable=False)
    aisle_code: Mapped[str] = mapped_column(String(50), nullable=False)
    shelf_number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    bin_number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    qr_code_token: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    node_running_number: Mapped[str | None] = mapped_column(String(100))
    running_number: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(50), default="active", nullable=False)
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    layout_node: Mapped["WhLayoutNode"] = relationship(back_populates="locations")
