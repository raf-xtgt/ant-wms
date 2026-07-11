import uuid
from datetime import datetime
from sqlalchemy import String, BigInteger, Text, DateTime, ForeignKey, func, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ShuffleTask(Base):
    """Maps to app_nwms_shuffle_task in schema.sql."""

    __tablename__ = "app_nwms_shuffle_task"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    warehouse_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_warehouse.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    product_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_product.guid", ondelete="CASCADE"), nullable=False
    )
    batch_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_inventory_batch.guid", ondelete="SET NULL")
    )
    from_location_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_wh_layout_node_location.guid", ondelete="CASCADE"), nullable=False
    )
    to_location_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_wh_layout_node_location.guid", ondelete="CASCADE"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(50), default="medium", nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    assigned_user_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_user.guid", ondelete="SET NULL")
    )
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )
    updated_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_shuffle_task_qty_positive"),
    )
