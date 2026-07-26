import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class DataImportJob(Base):
    """Maps to app_nwms_data_import_job in schema.sql."""

    __tablename__ = "app_nwms_data_import_job"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_user.guid", ondelete="SET NULL")
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    raw_dataset_urn: Mapped[str | None] = mapped_column(String(255))
    storage_path: Mapped[str | None] = mapped_column(String(500))
    warehouse_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_warehouse.guid", ondelete="CASCADE")
    )
    status: Mapped[str] = mapped_column(String(50), default="uploaded", nullable=False)
    mapping_json: Mapped[dict | None] = mapped_column(JSONB)
    validation_findings: Mapped[dict | None] = mapped_column(JSONB)
    generated_script_path: Mapped[str | None] = mapped_column(String(255))
    process_urn: Mapped[str | None] = mapped_column(String(255))
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )
