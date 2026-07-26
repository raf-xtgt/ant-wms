import csv
import io
import uuid
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation

from openpyxl import load_workbook
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_data_import_job_model import DataImportJob
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.schemas.app_nwms_data_import_job_schema import (
    CANONICAL_FIELDS,
    REQUIRED_CANONICAL_FIELDS,
    DataImportJobCreate,
    DataImportJobUpdate,
)
from app.services.storage_service import StorageService, build_object_path

PREVIEW_ROW_LIMIT = 20
MAX_REPORTED_ISSUES = 50
COMMIT_BATCH_SIZE = 500

CSV_SUFFIX = ".csv"
XLSX_SUFFIX = ".xlsx"
CONTENT_TYPES = {
    CSV_SUFFIX: "text/csv",
    XLSX_SUFFIX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

SEVERITY_ERROR = "error"
SEVERITY_WARNING = "warning"


class UnsupportedFileTypeError(Exception):
    pass


class EmptyFileError(Exception):
    pass


class InvalidMappingError(Exception):
    pass


class ImportJobStateError(Exception):
    pass


# ---------------------------------------------------------------------------
# Row streaming
#
# Both readers are lazy: the file is never materialised as a list of parsed rows.
# Callers pull rows one at a time and keep only bounded state (counters, the SKU
# set needed for duplicate detection, and at most COMMIT_BATCH_SIZE pending rows).
# ---------------------------------------------------------------------------


def _iter_csv_rows(raw: bytes) -> Iterator[list[str]]:
    buffer = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig", newline="")
    for row in csv.reader(buffer):
        yield [(cell or "").strip() for cell in row]


def _iter_xlsx_rows(raw: bytes) -> Iterator[list[str]]:
    workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        worksheet = workbook.active
        if worksheet is None:
            return
        for row in worksheet.iter_rows(values_only=True):
            yield ["" if cell is None else str(cell).strip() for cell in row]
    finally:
        workbook.close()


def _iter_rows(raw: bytes, filename: str) -> Iterator[list[str]]:
    if filename.lower().endswith(CSV_SUFFIX):
        yield from _iter_csv_rows(raw)
    elif filename.lower().endswith(XLSX_SUFFIX):
        yield from _iter_xlsx_rows(raw)
    else:
        raise UnsupportedFileTypeError(f"Unsupported file type: {filename}")


def _open_rows(raw: bytes, filename: str) -> tuple[list[str], Iterator[list[str]]]:
    """Returns the header row plus a lazy iterator positioned at the first data row."""
    rows = _iter_rows(raw, filename)
    headers = next(rows, None)
    if headers is None or not any(headers):
        raise EmptyFileError("File contains no header row")
    return [header.strip() for header in headers], rows


def _is_blank(row: list[str]) -> bool:
    return not any(cell.strip() for cell in row)


# ---------------------------------------------------------------------------
# Parsing / validation of a single mapped row
# ---------------------------------------------------------------------------


def _parse_non_negative_decimal(text: str) -> Decimal | None:
    try:
        value = Decimal(text.replace(",", "").strip())
    except (InvalidOperation, ValueError, AttributeError):
        return None
    if not value.is_finite() or value < 0:
        return None
    return value


def _parse_non_negative_int(text: str) -> int | None:
    value = _parse_non_negative_decimal(text)
    if value is None or value != value.to_integral_value():
        return None
    return int(value)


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
    values: dict[str, str], seen_skus: set[str], existing_skus: set[str]
) -> tuple[list[str], list[str]]:
    """Returns (errors, warnings) for one mapped row.

    Errors block the row from being imported. Warnings do not — a SKU that already
    exists for the tenant is reported so the wizard can surface it, but the commit
    step still upserts it.
    """
    errors: list[str] = []
    warnings: list[str] = []

    sku = values.get("sku", "").strip()
    name = values.get("name", "").strip()

    if not sku:
        errors.append("missing sku")
    if not name:
        errors.append("missing name")

    if sku:
        if sku in seen_skus:
            errors.append(f"duplicate sku '{sku}' within file")
        elif sku in existing_skus:
            warnings.append(f"sku '{sku}' already exists for this tenant and will be updated")

    unit_cost = values.get("unit_cost", "").strip()
    if unit_cost and _parse_non_negative_decimal(unit_cost) is None:
        errors.append(f"unit_cost '{unit_cost}' is not a non-negative number")

    for field in ("reorder_point", "quantity_on_hand"):
        raw_value = values.get(field, "").strip()
        if raw_value and _parse_non_negative_int(raw_value) is None:
            errors.append(f"{field} '{raw_value}' is not a non-negative integer")

    return errors, warnings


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


class DataImportJobService:
    def __init__(self, db: AsyncSession, storage: StorageService | None = None) -> None:
        self.db = db
        self.storage = storage or StorageService()

    # -- CRUD ---------------------------------------------------------------

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> DataImportJob | None:
        result = await self.db.execute(
            select(DataImportJob).where(
                DataImportJob.guid == guid, DataImportJob.tenant_guid == tenant_guid
            )
        )
        return result.scalar_one_or_none()

    async def list_jobs(
        self, tenant_guid: uuid.UUID, status: str | None = None, skip: int = 0, limit: int = 100
    ) -> tuple[list[DataImportJob], int]:
        query = select(DataImportJob).where(DataImportJob.tenant_guid == tenant_guid)
        count_query = select(func.count(DataImportJob.guid)).where(DataImportJob.tenant_guid == tenant_guid)

        if status:
            query = query.where(DataImportJob.status == status)
            count_query = count_query.where(DataImportJob.status == status)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(DataImportJob.created_date.desc()).offset(skip).limit(limit)
        )
        return list(result.scalars()), total

    async def create(self, payload: DataImportJobCreate, tenant_guid: uuid.UUID) -> DataImportJob:
        job = DataImportJob(
            tenant_guid=tenant_guid,
            uploaded_by=payload.uploaded_by,
            filename=payload.filename,
            raw_dataset_urn=payload.raw_dataset_urn,
            storage_path=payload.storage_path,
            status="uploaded",
        )
        self.db.add(job)
        await self.db.commit()
        await self.db.refresh(job)
        return job

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: DataImportJobUpdate) -> DataImportJob | None:
        job = await self.get_by_guid(guid, tenant_guid)
        if job is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(job, field, value)

        await self.db.commit()
        await self.db.refresh(job)
        return job

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        job = await self.get_by_guid(guid, tenant_guid)
        if job is None:
            return False
        await self.db.delete(job)
        await self.db.commit()
        return True

    # -- Import wizard ------------------------------------------------------

    async def upload_and_preview(
        self,
        filename: str,
        content: bytes,
        tenant_guid: uuid.UUID,
        warehouse_guid: uuid.UUID,
        uploaded_by: uuid.UUID | None = None,
    ) -> tuple[DataImportJob, list[str], list[list[str]]]:
        """Step 1 — persist the raw file to storage and return a column preview.

        The file itself is the staging artifact; nothing parsed is retained.
        """
        lowered = filename.lower()
        if not (lowered.endswith(CSV_SUFFIX) or lowered.endswith(XLSX_SUFFIX)):
            raise UnsupportedFileTypeError("Only .csv and .xlsx files are supported")
        if not content:
            raise EmptyFileError("Uploaded file is empty")

        job = DataImportJob(
            tenant_guid=tenant_guid,
            uploaded_by=uploaded_by,
            filename=filename,
            warehouse_guid=warehouse_guid,
            status="uploaded",
        )
        self.db.add(job)
        await self.db.flush()

        storage_path = build_object_path(tenant_guid, job.guid, filename)
        suffix = CSV_SUFFIX if lowered.endswith(CSV_SUFFIX) else XLSX_SUFFIX
        await self.storage.upload(storage_path, content, CONTENT_TYPES[suffix])

        job.storage_path = storage_path
        await self.db.commit()
        await self.db.refresh(job)

        headers, rows = _open_rows(content, filename)
        sample_rows: list[list[str]] = []
        for row in rows:
            if _is_blank(row):
                continue
            sample_rows.append([row[i] if i < len(row) else "" for i in range(len(headers))])
            if len(sample_rows) >= PREVIEW_ROW_LIMIT:
                break

        return job, headers, sample_rows

    async def validate_mapping(
        self, job_guid: uuid.UUID, tenant_guid: uuid.UUID, mapping: dict[str, str | None]
    ) -> dict | None:
        """Step 2 — stream every row through the validation checks.

        Persists the confirmed mapping and a capped findings summary onto the job.
        """
        job = await self.get_by_guid(job_guid, tenant_guid)
        if job is None:
            return None
        if not job.storage_path:
            raise ImportJobStateError("Import job has no stored file to validate")

        raw = await self.storage.download(job.storage_path)
        headers, rows = _open_rows(raw, job.filename)
        confirmed_mapping = _normalise_mapping(mapping, headers)

        existing_result = await self.db.execute(
            select(Product.sku).where(Product.tenant_guid == tenant_guid)
        )
        existing_skus = set(existing_result.scalars())

        seen_skus: set[str] = set()
        issues: list[dict] = []
        total_rows = valid_rows = invalid_rows = warning_rows = 0
        truncated = False

        for index, row in enumerate(rows):
            if _is_blank(row):
                continue
            total_rows += 1
            row_number = index + 2  # header occupies row 1

            values = _map_row(headers, row, confirmed_mapping)
            errors, warnings = _validate_row(values, seen_skus, existing_skus)

            sku = values.get("sku", "").strip()
            if sku:
                seen_skus.add(sku)

            if errors:
                invalid_rows += 1
            else:
                valid_rows += 1
            if warnings:
                warning_rows += 1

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
        }

        job.mapping_json = confirmed_mapping
        job.validation_findings = findings
        job.status = "validating"
        await self.db.commit()
        await self.db.refresh(job)

        return findings

    async def commit_import(self, job_guid: uuid.UUID, tenant_guid: uuid.UUID) -> dict | None:
        """Step 3 — re-stream the file and write products + unlocated inventory."""
        job = await self.get_by_guid(job_guid, tenant_guid)
        if job is None:
            return None
        if not job.storage_path:
            raise ImportJobStateError("Import job has no stored file to commit")
        if not job.mapping_json:
            raise ImportJobStateError("Import job has no confirmed mapping — run validate first")
        if not job.warehouse_guid:
            raise ImportJobStateError("Import job has no warehouse — re-upload with a warehouse selected")

        raw = await self.storage.download(job.storage_path)
        headers, rows = _open_rows(raw, job.filename)
        confirmed_mapping = _normalise_mapping(dict(job.mapping_json), headers)

        existing_result = await self.db.execute(
            select(Product.sku).where(Product.tenant_guid == tenant_guid)
        )
        existing_skus = set(existing_result.scalars())

        seen_skus: set[str] = set()
        counters = {
            "imported": 0,
            "skipped": 0,
            "products_created": 0,
            "products_updated": 0,
            "putaway_tasks_created": 0,
        }
        batch: list[dict[str, str]] = []

        for row in rows:
            if _is_blank(row):
                continue

            values = _map_row(headers, row, confirmed_mapping)
            errors, _ = _validate_row(values, seen_skus, existing_skus)

            sku = values.get("sku", "").strip()
            if sku:
                seen_skus.add(sku)

            if errors:
                counters["skipped"] += 1
                continue

            batch.append(values)
            if len(batch) >= COMMIT_BATCH_SIZE:
                await self._flush_batch(batch, tenant_guid, job.warehouse_guid, job.guid, counters)
                batch = []

        if batch:
            await self._flush_batch(batch, tenant_guid, job.warehouse_guid, job.guid, counters)

        findings = dict(job.validation_findings or {})
        findings.update(
            {
                "imported": counters["imported"],
                "skipped": counters["skipped"],
                "products_created": counters["products_created"],
                "products_updated": counters["products_updated"],
                "putaway_tasks_created": counters["putaway_tasks_created"],
            }
        )
        job.validation_findings = findings
        job.status = "completed"
        await self.db.commit()
        await self.db.refresh(job)

        return counters

    async def _flush_batch(
        self,
        batch: list[dict[str, str]],
        tenant_guid: uuid.UUID,
        warehouse_guid: uuid.UUID,
        job_guid: uuid.UUID,
        counters: dict[str, int],
    ) -> None:
        """Upserts one batch of products and adds their unlocated inventory rows.

        Each new unlocated inventory row also gets a matching putaway task so the
        stock surfaces on the Putaway tab instead of just existing silently.
        """
        skus = [values["sku"].strip() for values in batch]
        result = await self.db.execute(
            select(Product).where(Product.tenant_guid == tenant_guid, Product.sku.in_(skus))
        )
        products_by_sku = {product.sku: product for product in result.scalars()}

        pending: list[tuple[Product, int]] = []

        for values in batch:
            sku = values["sku"].strip()
            product = products_by_sku.get(sku)

            unit_cost = _parse_non_negative_decimal(values.get("unit_cost", "").strip())
            reorder_point = _parse_non_negative_int(values.get("reorder_point", "").strip())
            quantity = _parse_non_negative_int(values.get("quantity_on_hand", "").strip()) or 0

            if product is None:
                attributes = {
                    "tenant_guid": tenant_guid,
                    "sku": sku,
                    "name": values.get("name", "").strip(),
                }
                if values.get("description", "").strip():
                    attributes["description"] = values["description"].strip()
                if values.get("category", "").strip():
                    attributes["category"] = values["category"].strip()
                if unit_cost is not None:
                    attributes["unit_cost"] = unit_cost
                if reorder_point is not None:
                    attributes["reorder_point"] = reorder_point

                product = Product(**attributes)
                self.db.add(product)
                products_by_sku[sku] = product
                counters["products_created"] += 1
            else:
                # Only overwrite fields the file actually supplies, so a partial
                # mapping never blanks out existing product data.
                if values.get("name", "").strip():
                    product.name = values["name"].strip()
                if values.get("description", "").strip():
                    product.description = values["description"].strip()
                if values.get("category", "").strip():
                    product.category = values["category"].strip()
                if unit_cost is not None:
                    product.unit_cost = unit_cost
                if reorder_point is not None:
                    product.reorder_point = reorder_point
                counters["products_updated"] += 1

            counters["imported"] += 1
            pending.append((product, quantity))

        # Flush so newly created products have their guids before inventory rows
        # reference them.
        await self.db.flush()

        created_inventory: list[Inventory] = []
        for product, quantity in pending:
            if quantity > 0:
                inventory = Inventory(
                    tenant_guid=tenant_guid,
                    product_guid=product.guid,
                    batch_guid=None,
                    layout_node_location_guid=None,
                    quantity_on_hand=quantity,
                )
                self.db.add(inventory)
                created_inventory.append(inventory)

        # Flush so the new inventory rows have their guids before putaway tasks
        # link back to them.
        await self.db.flush()

        for inventory in created_inventory:
            self.db.add(
                PutawayTask(
                    tenant_guid=tenant_guid,
                    warehouse_guid=warehouse_guid,
                    product_guid=inventory.product_guid,
                    batch_guid=inventory.batch_guid,
                    source="inventory_upload",
                    source_guid=job_guid,
                    quantity=inventory.quantity_on_hand,
                    inventory_guid=inventory.guid,
                    status="pending",
                )
            )
            counters["putaway_tasks_created"] += 1

        await self.db.flush()
