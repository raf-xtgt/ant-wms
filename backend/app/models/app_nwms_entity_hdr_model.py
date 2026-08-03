import uuid
from datetime import datetime
from sqlalchemy import String, Text, DateTime, ForeignKey, CheckConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class EntityHdr(Base):
    """Maps to app_nwms_entity_hdr in schema.sql.

    One table for both sides of a transaction, discriminated by entity_type:
    SUPPLIER (who a PO is issued to) and BUYER (who an outbound order ships to).
    """

    __tablename__ = "app_nwms_entity_hdr"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(50), default="active", nullable=False)
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('SUPPLIER', 'BUYER')", name="ck_entity_hdr_entity_type"
        ),
    )
