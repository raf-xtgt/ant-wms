import uuid
from datetime import datetime
from sqlalchemy import BigInteger, DateTime, ForeignKey, func, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class OrderItem(Base):
    """Maps to app_nwms_order_item in schema.sql."""

    __tablename__ = "app_nwms_order_item"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    order_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_order.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    product_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_product.guid", ondelete="CASCADE"), nullable=False
    )
    quantity_requested: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    quantity_picked: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    order: Mapped["Order"] = relationship(back_populates="items")

    __table_args__ = (
        CheckConstraint("quantity_requested > 0", name="ck_order_item_qty_requested_positive"),
        CheckConstraint("quantity_picked >= 0", name="ck_order_item_qty_picked_non_negative"),
    )
