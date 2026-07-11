import uuid
from datetime import datetime
from sqlalchemy import String, Text, Numeric, BigInteger, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Product(Base):
    """Maps to app_nwms_product in schema.sql."""

    __tablename__ = "app_nwms_product"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False
    )
    sku: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    unit_cost: Mapped[float] = mapped_column(Numeric(12, 2), default=0.00, nullable=False)
    category: Mapped[str | None] = mapped_column(String(255))
    reorder_point: Mapped[int] = mapped_column(BigInteger, default=10, nullable=False)
    demand_classification: Mapped[str] = mapped_column(String(50), default="stable-demand", nullable=False)
    demand_rationale: Mapped[str | None] = mapped_column(Text)
    last_analysis_date: Mapped[datetime | None] = mapped_column(DateTime())
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    # Relationships
    batches: Mapped[list["InventoryBatch"]] = relationship(back_populates="product", cascade="all, delete-orphan")
