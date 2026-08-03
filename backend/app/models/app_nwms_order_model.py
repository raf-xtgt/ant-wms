import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Order(Base):
    """Maps to app_nwms_order in schema.sql."""

    __tablename__ = "app_nwms_order"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    warehouse_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_warehouse.guid", ondelete="CASCADE"), nullable=False
    )
    # The customer this order ships to (app_nwms_entity_hdr, entity_type='BUYER') —
    # not the tenant's own operational identity. Nullable: not every order is tied
    # to a resolved buyer record yet (PRD §3.9, FR-3.9.13).
    buyer_entity_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_entity_hdr.guid", ondelete="SET NULL")
    )
    order_number: Mapped[str] = mapped_column(String(100), nullable=False)
    channel: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    order_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    items: Mapped[list["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    picking_routes: Mapped[list["PickingRoute"]] = relationship(back_populates="order", cascade="all, delete-orphan")
