import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_grn_import_job_model import GrnImportJob
from app.models.app_nwms_grn_item_model import GrnItem
from app.models.app_nwms_grn_model import Grn
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.schemas.app_nwms_grn_import_job_schema import (
    CANONICAL_FIELDS,
    REQUIRED_CANONICAL_FIELDS,
)
from app.services.app_nwms_grn_service import GrnService
from app.services.file_row_streaming import (
    EmptyFileError,
    UnsupportedFileTypeError,
    content_type_for,
    has_supported_suffix,
    is_blank,
    open_rows,
)
from app.services.storage_service import StorageService, build_object_path

# Re-exported so the router can map every failure mode from one import.
__all__ = [
    "GrnImportJobService",
    "EmptyFileError",
    "GrnImportJobStateError",
    "InvalidMappingError",
    "UnsupportedFileTypeError",
]

PREVIEW_ROW_LIMIT = 20
MAX_REPORTED_ISSUES = 50
MAX_REPORTED_UNKNOWN_SKUS = 200

SEVERITY_ERROR = "error"
SEVERITY_WARNING = "warning"

# Fallbacks tried after fromisoformat, which already covers ISO-8601 and the
# "YYYY-MM-DD HH:MM:SS" that openpyxl datetime cells stringify to.
_DATE_FORMATS = ("%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y")


class InvalidMappingError(Exception):
    pass


class GrnImportJobStateError(Exception):
    pass


# ---------------------------------------------------------------------------
# Parsing / validation of a single mapped row
# ---------------------------------------------------------------------------


def _parse_positive_int(text: str) -> int | None:
    """GRN lines carry a received quantity, which must be a whole number above zero."""
    try:
        value = Decimal(text.replace(",", "").strip())
    except (InvalidOperation, ValueError, AttributeError):
        return None
    if not value.is_finite() or value <= 0 or value != value.to_integral_value():
        return None
    return int(value)


def _parse_date(text: str) -> datetime | None:
    cleaned = text.strip()
    if not cleaned:
        return None
    try:
        return datetime.fromisoformat(cleaned)
    except ValueError:
        pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    return None


def _map_row(headers: list[str], row: list[str], mapping: dict[str, str | None]) -> dict[str, str]:
    """Projects a raw row onto canonical field names using the confirmed mapping."""
    mapped: dict[str, str] = {}
    for index, header in enumerate(headers):
        field = mapping.get(header)
        if not field:
            continue
        mapped[field] = row[index].strip() if index < len(row) else ""
    return mapped


def _validate_row(
    values: dict[str, str], known_skus: set[str], known_location_codes: set[str]
) -> tuple[list[str], list[str], str | None]:
    """Returns (errors, warnings, unknown_sku) for one mapped row.

    Errors block the row from being imported. An unknown SKU is neither — it is
    handed back separately so the wizard can offer create-or-skip, which is the
    one resolution the user can actually make. A location_code that does not
    resolve has no such path, so it is a plain error.
    """
    errors: list[str] = []
    warnings: list[str] = []
    unknown_sku: str | None = None

    sku = values.get("sku", "").strip()
    if not sku:
        errors.append("missing sku")

    raw_quantity = values.get("quantity_received", "").strip()
    if not raw_quantity:
        errors.append("missing quantity_received")
    elif _parse_positive_int(raw_quantity) is None:
        errors.append(f"quantity_received '{raw_quantity}' is not a positive whole number")

    raw_expiration = values.get("expiration_date", "").strip()
    if raw_expiration and _parse_date(raw_expiration) is None:
        errors.append(f"expiration_date '{raw_expiration}' is not a recognisable date")

    location_code = values.get("location_code", "").strip()
    if location_code and location_code not in known_location_codes:
        errors.append(
            f"location_code '{location_code}' does not exist in this warehouse"
        )

    # Only worth resolving a SKU on a row that is otherwise importable — flagging
    # an unknown SKU on a row that will be skipped anyway just adds noise.
    if sku and not errors:
        if sku not in known_skus:
            unknown_sku = sku
            warnings.append(f"sku '{sku}' is not a known product yet")

    return errors, warnings, unknown_sku


def _normalise_mapping(mapping: dict[str, str | None], headers: list[str]) -> dict[str, str | None]:
    """Validates the mapping against the file's headers and the canonical field list."""
    unknown_fields = {
        field for field in mapping.values() if field and field not in CANONICAL_FIELDS
    }
    if unknown_fields:
        raise InvalidMappingError(
            f"Unknown canonical field(s): {', '.join(sorted(unknown_fields))}. "
            f"Allowed: {', '.join(CANONICAL_FIELDS)}"
        )

    unknown_columns = {column for column in mapping if column not in headers}
    if unknown_columns:
        raise InvalidMappingError(
            f"Mapping references column(s) not present in the file: {', '.join(sorted(unknown_columns))}"
        )

    targets = [field for field in mapping.values() if field]
    duplicates = {field for field in targets if targets.count(field) > 1}
    if duplicates:
        raise InvalidMappingError(
            f"Canonical field(s) mapped more than once: {', '.join(sorted(duplicates))}"
        )

    missing = [field for field in REQUIRED_CANONICAL_FIELDS if field not in targets]
    if missing:
        raise InvalidMappingError(f"Mapping is missing required field(s): {', '.join(missing)}")

    return mapping


class GrnImportJobService:
    """Upload → validate → commit wizard for bulk GRN files.

    Depends on GrnService for numbering and downstream-record creation. That
    dependency is one-directional by design: GrnService knows nothing about
    imports, so the manual GRN flow and the bulk flow can never diverge on what
    "a finalized GRN" means.
    """

    def __init__(self, db: AsyncSession, storage: StorageService | None = None) -> None:
        self.db = db
        self.storage = storage or StorageService()
        self.grn_service = GrnService(db)

    # -- Lookups ------------------------------------------------------------

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> GrnImportJob | None:
        result = await self.db.execute(
            select(GrnImportJob).where(
                GrnImportJob.guid == guid, GrnImportJob.tenant_guid == tenant_guid
            )
        )
        return result.scalar_one_or_none()

    async def list_jobs(
        self, tenant_guid: uuid.UUID, status: str | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[GrnImportJob], int]:
        query = select(GrnImportJob).where(GrnImportJob.tenant_guid == tenant_guid)
        count_query = select(func.count(GrnImportJob.guid)).where(
            GrnImportJob.tenant_guid == tenant_guid
        )

        if status:
            query = query.where(GrnImportJob.status == status)
            count_query = count_query.where(GrnImportJob.status == status)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(GrnImportJob.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def _product_guids_by_sku(self, tenant_guid: uuid.UUID) -> dict[str, uuid.UUID]:
        result = await self.db.execute(
            select(Product.sku, Product.guid).where(Product.tenant_guid == tenant_guid)
        )
        return {sku: guid for sku, guid in result.all()}

    async def _location_guids_by_code(
        self, tenant_guid: uuid.UUID, warehouse_guid: uuid.UUID
    ) -> dict[str, uuid.UUID]:
        """Locations live under layout nodes, so the warehouse filter goes via the node."""
        result = await self.db.execute(
            select(WhLayoutNodeLocation.location_code, WhLayoutNodeLocation.guid)
            .join(WhLayoutNode, WhLayoutNodeLocation.layout_node_guid == WhLayoutNode.guid)
            .where(
                WhLayoutNodeLocation.tenant_guid == tenant_guid,
                WhLayoutNode.warehouse_guid == warehouse_guid,
            )
        )
        return {code: guid for code, guid in result.all()}

    # -- Import wizard ------------------------------------------------------

    async def upload_and_preview(
        self,
        filename: str,
        content: bytes,
        warehouse_guid: uuid.UUID,
        tenant_guid: uuid.UUID,
        uploaded_by: uuid.UUID | None = None,
    ) -> tuple[GrnImportJob, list[str], list[list[str]]]:
        """Step 1 — persist the raw file to storage and return a column preview."""
        if not has_supported_suffix(filename):
            raise UnsupportedFileTypeError("Only .csv and .xlsx files are supported")
        if not content:
            raise EmptyFileError("Uploaded file is empty")

        job = GrnImportJob(
            tenant_guid=tenant_guid,
            uploaded_by=uploaded_by,
            warehouse_guid=warehouse_guid,
            filename=filename,
            status="uploaded",
        )
        self.db.add(job)
        await self.db.flush()

        storage_path = build_object_path(tenant_guid, job.guid, filename)
        await self.storage.upload(storage_path, content, content_type_for(filename))

        job.storage_path = storage_path
        await self.db.commit()
        await self.db.refresh(job)

        headers, rows = open_rows(content, filename)
        sample_rows: list[list[str]] = []
        for row in rows:
            if is_blank(row):
                continue
            sample_rows.append([row[i] if i < len(row) else "" for i in range(len(headers))])
            if len(sample_rows) >= PREVIEW_ROW_LIMIT:
                break

        return job, headers, sample_rows

    async def validate_mapping(
        self, job_guid: uuid.UUID, tenant_guid: uuid.UUID, mapping: dict[str, str | None]
    ) -> dict | None:
        """Step 2 — stream every row through the validation checks.

        Persists the confirmed mapping, a capped findings summary, and the list of
        SKUs the user still has to resolve.
        """
        job = await self.get_by_guid(job_guid, tenant_guid)
        if job is None:
            return None
        if not job.storage_path:
            raise GrnImportJobStateError("Import job has no stored file to validate")
        if job.status == "committed":
            raise GrnImportJobStateError("Import job has already been committed")

        raw = await self.storage.download(job.storage_path)
        headers, rows = open_rows(raw, job.filename)
        confirmed_mapping = _normalise_mapping(mapping, headers)

        known_skus = set(await self._product_guids_by_sku(tenant_guid))
        known_location_codes = set(
            await self._location_guids_by_code(tenant_guid, job.warehouse_guid)
        )

        issues: list[dict] = []
        unknown_skus: list[dict] = []
        total_rows = valid_rows = invalid_rows = warning_rows = 0
        truncated = False

        for index, row in enumerate(rows):
            if is_blank(row):
                continue
            total_rows += 1
            row_number = index + 2  # header occupies row 1

            values = _map_row(headers, row, confirmed_mapping)
            errors, warnings, unknown_sku = _validate_row(
                values, known_skus, known_location_codes
            )

            if errors:
                invalid_rows += 1
            else:
                valid_rows += 1
            if warnings:
                warning_rows += 1

            if unknown_sku and len(unknown_skus) < MAX_REPORTED_UNKNOWN_SKUS:
                unknown_skus.append({"row": row_number, "sku": unknown_sku})

            for issue, severity in [(e, SEVERITY_ERROR) for e in errors] + [
                (w, SEVERITY_WARNING) for w in warnings
            ]:
                if len(issues) < MAX_REPORTED_ISSUES:
                    issues.append({"row": row_number, "issue": issue, "severity": severity})
                else:
                    truncated = True

        findings = {
            "total_rows": total_rows,
            "valid_rows": valid_rows,
            "invalid_rows": invalid_rows,
            "warning_rows": warning_rows,
            "issues": issues,
            "issues_truncated": truncated,
            "unknown_skus": unknown_skus,
        }

        job.mapping_json = confirmed_mapping
        job.validation_findings = findings
        job.status = "validated"
        await self.db.commit()
        await self.db.refresh(job)

        return findings

    async def commit_import(
        self,
        job_guid: uuid.UUID,
        tenant_guid: uuid.UUID,
        uploaded_by: uuid.UUID | None = None,
        unknown_sku_resolutions: dict[int, str] | None = None,
    ) -> dict | None:
        """Step 3 — re-stream the file into one finalized GRN plus its downstream rows.

        The GRN skips Draft entirely: a bulk upload is an already-agreed receipt,
        so there is no line-editing phase to protect.
        """
        job = await self.get_by_guid(job_guid, tenant_guid)
        if job is None:
            return None
        if not job.storage_path:
            raise GrnImportJobStateError("Import job has no stored file to commit")
        if not job.mapping_json:
            raise GrnImportJobStateError(
                "Import job has no confirmed mapping — run validate first"
            )
        if job.status == "committed":
            raise GrnImportJobStateError("Import job has already been committed")

        resolutions = unknown_sku_resolutions or {}

        raw = await self.storage.download(job.storage_path)
        headers, rows = open_rows(raw, job.filename)
        confirmed_mapping = _normalise_mapping(dict(job.mapping_json), headers)

        product_guids_by_sku = await self._product_guids_by_sku(tenant_guid)
        location_guids_by_code = await self._location_guids_by_code(
            tenant_guid, job.warehouse_guid
        )
        known_skus = set(product_guids_by_sku)
        known_location_codes = set(location_guids_by_code)

        grn = Grn(
            tenant_guid=tenant_guid,
            grn_number=await self.grn_service._next_grn_number(tenant_guid),
            uploaded_by=uploaded_by or job.uploaded_by,
            warehouse_guid=job.warehouse_guid,
            status="uploaded",
            doc_status="FINAL",
        )
        self.db.add(grn)
        await self.db.flush()

        pending: list[dict] = []
        products_created = 0
        skipped_count = 0

        for index, row in enumerate(rows):
            if is_blank(row):
                continue
            row_number = index + 2

            values = _map_row(headers, row, confirmed_mapping)
            errors, _, unknown_sku = _validate_row(values, known_skus, known_location_codes)
            if errors:
                skipped_count += 1
                continue

            sku = values.get("sku", "").strip()
            if unknown_sku:
                # No answer for this row means skip — never invent a product the
                # user did not explicitly ask for.
                if resolutions.get(row_number) != "create":
                    skipped_count += 1
                    continue
                if sku not in product_guids_by_sku:
                    product = Product(
                        tenant_guid=tenant_guid,
                        sku=sku,
                        name=values.get("product_name", "").strip() or sku,
                    )
                    self.db.add(product)
                    await self.db.flush()
                    product_guids_by_sku[sku] = product.guid
                    known_skus.add(sku)
                    products_created += 1

            location_code = values.get("location_code", "").strip()
            pending.append(
                {
                    "product_guid": product_guids_by_sku[sku],
                    "batch_number": values.get("batch_number", "").strip() or None,
                    "expiration_date": _parse_date(values.get("expiration_date", "")),
                    "quantity_received": _parse_positive_int(values["quantity_received"]),
                    "target_location_guid": location_guids_by_code.get(location_code)
                    if location_code
                    else None,
                }
            )

        items = [
            GrnItem(
                tenant_guid=tenant_guid,
                grn_guid=grn.guid,
                quantity_stored=0,
                **line,
            )
            for line in pending
        ]
        self.db.add_all(items)
        # Flush so every item has a guid before the putaway tasks point back at them.
        await self.db.flush()

        await self.grn_service.create_downstream_records(grn, items)

        findings = dict(job.validation_findings or {})
        findings.update(
            {
                "items_created": len(items),
                "products_created": products_created,
                "skipped_count": skipped_count,
            }
        )
        job.validation_findings = findings
        job.status = "committed"
        job.grn_guid = grn.guid

        # One commit for the GRN, its lines, the downstream inventory/putaway rows
        # and the job's own state — a half-imported GRN is not a recoverable thing.
        await self.db.commit()
        await self.db.refresh(grn)

        return {
            "grn_guid": grn.guid,
            "grn_number": grn.grn_number,
            "items_created": len(items),
            "products_created": products_created,
            "skipped_count": skipped_count,
        }
