import uuid
from datetime import datetime
from sqlalchemy import String, BigInteger, Numeric, Text, DateTime, ForeignKey, func, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class GrnItem(Base):
    """Maps to app_nwms_grn_item in schema.sql."""

    __tablename__ = "app_nwms_grn_item"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    grn_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_grn.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    product_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_product.guid", ondelete="CASCADE"), nullable=False
    )
    batch_number: Mapped[str | None] = mapped_column(String(100))
    expiration_date: Mapped[datetime | None] = mapped_column(DateTime())
    quantity_received: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    quantity_stored: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    target_location_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_wh_layout_node_location.guid", ondelete="SET NULL")
    )
    ai_confidence: Mapped[float | None] = mapped_column(Numeric(5, 2))
    ai_allocation_rationale: Mapped[str | None] = mapped_column(Text)
    # Both stay NULL unless the parent GRN has a linked PO. Set by
    # PurchaseOrderMatchingService at finalize time (agent_specifications.md §9).
    matched_po_item_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_purchase_order_item.guid", ondelete="SET NULL")
    )
    match_status: Mapped[str | None] = mapped_column(String(50))
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    grn: Mapped["Grn"] = relationship(back_populates="items")

    __table_args__ = (
        CheckConstraint("quantity_received > 0", name="ck_grn_item_qty_received_positive"),
        CheckConstraint("quantity_stored >= 0", name="ck_grn_item_qty_stored_non_negative"),
    )
