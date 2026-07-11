import uuid
from datetime import datetime
from sqlalchemy import BigInteger, String, DateTime, ForeignKey, func, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class PickingStep(Base):
    """Maps to app_nwms_picking_step in schema.sql."""

    __tablename__ = "app_nwms_picking_step"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    route_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_picking_route.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    step_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    product_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_product.guid", ondelete="CASCADE"), nullable=False
    )
    location_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_wh_layout_node_location.guid", ondelete="CASCADE"), nullable=False
    )
    quantity_to_pick: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quantity_actually_picked: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    route: Mapped["PickingRoute"] = relationship(back_populates="steps")

    __table_args__ = (
        CheckConstraint("quantity_to_pick > 0", name="ck_picking_step_qty_to_pick_positive"),
        CheckConstraint("quantity_actually_picked >= 0", name="ck_picking_step_qty_picked_non_negative"),
    )
