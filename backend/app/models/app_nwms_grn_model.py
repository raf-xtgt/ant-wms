import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Grn(Base):
    """Maps to app_nwms_grn in schema.sql."""

    __tablename__ = "app_nwms_grn"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    grn_number: Mapped[str] = mapped_column(String(100), nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_user.guid", ondelete="SET NULL")
    )
    warehouse_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_warehouse.guid", ondelete="CASCADE")
    )
    # Nullable on purpose — an off-PO/ad-hoc receipt skips 2-way matching entirely
    # and keeps today's catalog-based behaviour (agent_specifications.md §9).
    po_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_purchase_order.guid", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(50), default="uploaded", nullable=False)
    doc_status: Mapped[str] = mapped_column(String(50), default="DRAFT", nullable=False)
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    items: Mapped[list["GrnItem"]] = relationship(back_populates="grn", cascade="all, delete-orphan")
