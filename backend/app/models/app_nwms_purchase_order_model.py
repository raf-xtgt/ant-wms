import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class PurchaseOrder(Base):
    """Maps to app_nwms_purchase_order in schema.sql."""

    __tablename__ = "app_nwms_purchase_order"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    po_number: Mapped[str] = mapped_column(String(100), nullable=False)
    supplier_entity_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_entity_hdr.guid", ondelete="RESTRICT"), nullable=False
    )
    warehouse_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_warehouse.guid", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(50), default="open", nullable=False)
    doc_status: Mapped[str] = mapped_column(String(50), default="DRAFT", nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_user.guid", ondelete="SET NULL")
    )
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    items: Mapped[list["PurchaseOrderItem"]] = relationship(
        back_populates="purchase_order", cascade="all, delete-orphan"
    )
