import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class InventoryBatch(Base):
    """Maps to app_nwms_inventory_batch in schema.sql."""

    __tablename__ = "app_nwms_inventory_batch"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    product_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_product.guid", ondelete="CASCADE"), nullable=False
    )
    batch_number: Mapped[str] = mapped_column(String(100), nullable=False)
    expiration_date: Mapped[datetime | None] = mapped_column(DateTime())
    manufactured_date: Mapped[datetime | None] = mapped_column(DateTime())
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    product: Mapped["Product"] = relationship(back_populates="batches")
