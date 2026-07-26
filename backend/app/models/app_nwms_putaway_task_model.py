import uuid
from datetime import datetime
from sqlalchemy import String, BigInteger, Numeric, Text, DateTime, ForeignKey, func, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class PutawayTask(Base):
    """Maps to app_nwms_putaway_task in schema.sql.

    source/source_guid is a soft link back to whatever triggered the task:
    app_nwms_data_import_job.guid when source == 'inventory_upload',
    app_nwms_grn_item.guid when source == 'grn_item'. No FK, since the
    referenced table varies by source.
    """

    __tablename__ = "app_nwms_putaway_task"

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
    inventory_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_inventory.guid", ondelete="SET NULL")
    )
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    source_guid: Mapped[uuid.UUID | None] = mapped_column()
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    suggested_location_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_wh_layout_node_location.guid", ondelete="SET NULL")
    )
    confirmed_location_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_wh_layout_node_location.guid", ondelete="SET NULL")
    )
    ai_confidence: Mapped[float | None] = mapped_column(Numeric(5, 2))
    ai_allocation_rationale: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False, index=True)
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
        CheckConstraint("quantity > 0", name="ck_putaway_task_qty_positive"),
    )
