import uuid
from datetime import datetime
from sqlalchemy import BigInteger, DateTime, ForeignKey, func, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class PurchaseOrderItem(Base):
    """Maps to app_nwms_purchase_order_item in schema.sql.

    `quantity_received` accumulates across every GRN matched against this line,
    which is what lets one open PO be received over several deliveries.
    """

    __tablename__ = "app_nwms_purchase_order_item"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    po_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_purchase_order.guid", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    product_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_product.guid", ondelete="CASCADE"), nullable=False
    )
    quantity_ordered: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quantity_received: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    purchase_order: Mapped["PurchaseOrder"] = relationship(back_populates="items")

    __table_args__ = (
        CheckConstraint("quantity_ordered > 0", name="ck_po_item_qty_ordered_positive"),
        CheckConstraint(
            "quantity_received >= 0", name="ck_po_item_qty_received_non_negative"
        ),
    )
