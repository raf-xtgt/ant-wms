import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class GrnImportJob(Base):
    """Maps to app_nwms_grn_import_job in schema.sql.

    The GRN counterpart of DataImportJob — same wizard shape (upload → validate →
    commit, with the stored file as the only staging artifact), but its own table:
    the two pipelines share nothing but low-level row streaming, and commit here
    produces a GRN rather than products and loose inventory.
    """

    __tablename__ = "app_nwms_grn_import_job"

    guid: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_tenant.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_user.guid", ondelete="SET NULL")
    )
    warehouse_guid: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_nwms_warehouse.guid", ondelete="CASCADE"), nullable=False, index=True
    )
    # Set at upload time when the operator names a PO this delivery is against.
    # Nullable for the same reason app_nwms_grn.po_guid is: an off-PO bulk receipt
    # is fully supported and skips 2-way matching. When it *is* set, commit gates
    # downstream records on the match outcome exactly like GrnService.finalize().
    po_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_purchase_order.guid", ondelete="SET NULL")
    )
    # Null until commit succeeds — then it points at the GRN this file produced.
    grn_guid: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_nwms_grn.guid", ondelete="SET NULL")
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(50), default="uploaded", nullable=False)
    mapping_json: Mapped[dict | None] = mapped_column(JSONB)
    validation_findings: Mapped[dict | None] = mapped_column(JSONB)
    created_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now()
    )
    updated_date: Mapped[datetime] = mapped_column(
        DateTime(), server_default=func.now(), onupdate=func.now()
    )
