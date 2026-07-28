import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class PickingRoute(Base):
    """Maps to app_nwms_picking_route in schema.sql."""

    __tablename__ = "app_nwms_picking_route"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    order_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_order.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_user_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_user.guid", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(50), default="generated", nullable=False)
    generation_method: Mapped[str] = mapped_column(
        String(50), default="deterministic", nullable=False
    )
    optimized_path_json: Mapped[dict | None] = mapped_column(JSONB)
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    order: Mapped["Order"] = relationship(back_populates="picking_routes")
    steps: Mapped[list["PickingStep"]] = relationship(back_populates="route", cascade="all, delete-orphan")
