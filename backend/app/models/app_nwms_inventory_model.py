import uuid
from datetime import datetime
from sqlalchemy import BigInteger, DateTime, ForeignKey, func, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Inventory(Base):
    """Maps to app_nwms_inventory in schema.sql."""

    __tablename__ = "app_nwms_inventory"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    product_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_product.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_inventory_batch.guid", ondelete="SET NULL")
    )
    layout_node_location_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_wh_layout_node_location.guid", ondelete="SET NULL"), index=True
    )
    quantity_on_hand: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    last_movement_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("quantity_on_hand >= 0", name="ck_inventory_qty_non_negative"),
    )
