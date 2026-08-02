import asyncio
import logging
import uuid
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_data_import_job_model import DataImportJob
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.schemas.app_nwms_data_import_job_schema import (
    CANONICAL_FIELDS,
    REQUIRED_CANONICAL_FIELDS,
    DataImportJobCreate,
    DataImportJobUpdate,
)
from app.services.datahub_codegen_publisher import (
    SCRIPT_CONTENT_TYPE,
    CodegenResult,
    DataHubCodegenPublisher,
    confirmed_confidence_scores,
    render_transform_script,
    script_object_path,
)
from app.services.datahub_import_publisher import DataHubImportPublisher, PublishResult
from app.services.file_row_streaming import (
    CONTENT_TYPES,
    CSV_SUFFIX,
    XLSX_SUFFIX,
    EmptyFileError,
    UnsupportedFileTypeError,
    is_blank as _is_blank,
    open_rows as _open_rows,
)
from app.services.storage_service import StorageService, build_object_path

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.agents.data_engineer import MappingProposal

# Re-exported so existing importers (the router, tests) keep resolving these from
# here even though they now live in file_row_streaming.
__all__ = [
    "DataImportJobService",
    "EmptyFileError",
    "ImportJobStateError",
    "InvalidMappingError",
    "UnsupportedFileTypeError",
]

logger = logging.getLogger(__name__)

PREVIEW_ROW_LIMIT = 20
MAX_REPORTED_ISSUES = 50
COMMIT_BATCH_SIZE = 500

SEVERITY_ERROR = "error"
SEVERITY_WARNING = "warning"


class InvalidMappingError(Exception):
    pass


class ImportJobStateError(Exception):
    pass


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
    values: dict[str, str],
    seen_skus: set[str],
    existing_skus: set[str],
    known_location_codes: set[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Returns (errors, warnings) for one mapped row.

    Errors block the row from being imported. Warnings do not — a SKU that already
    exists for the tenant is reported so the wizard can surface it, but the commit
    step still upserts it. An unrecognised `location_code` is likewise a warning:
    rejecting an otherwise-good product row over a typo'd bin code would lose real
    stock data, so the row is imported unlocated and picked up by putaway instead.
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

    # Referential check (agent_specifications.md §2 step 6): a supplied bin code
    # must resolve to a real location for this tenant.
    location_code = values.get("location_code", "").strip()
    if location_code and known_location_codes is not None:
        if location_code not in known_location_codes:
            warnings.append(
                f"location_code '{location_code}' does not exist in this warehouse — "
                "the stock will be imported unlocated and queued for putaway"
            )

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
    def __init__(
        self,
        db: AsyncSession,
        storage: StorageService | None = None,
        datahub: DataHubImportPublisher | None = None,
        codegen: DataHubCodegenPublisher | None = None,
    ) -> None:
        self.db = db
        self.storage = storage or StorageService()
        # Constructed eagerly but connects lazily — building it here is what lets
        # a test inject a fake client without patching module globals.
        self.datahub = datahub or DataHubImportPublisher()
        self.codegen = codegen or DataHubCodegenPublisher()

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

    async def propose_mapping(
        self, job_guid: uuid.UUID, tenant_guid: uuid.UUID
    ) -> tuple[DataImportJob, "MappingProposal"] | None:
        """Ask the Data Engineer Agent what this file's columns mean.

        Reads nothing but the already-staged file and writes nothing at all — the
        proposal exists to pre-fill the mapping step, and `/validate` and
        `/commit` still own everything that gets persisted.
        """
        # Imported here rather than at module scope: the ADK runtime is heavy, and
        # the import wizard's other two steps have no business paying for it.
        from app.agents.data_engineer import propose_mapping as run_agent

        job = await self.get_by_guid(job_guid, tenant_guid)
        if job is None:
            return None
        if not job.storage_path:
            raise ImportJobStateError("Import job has no stored file to map")

        raw = await self.storage.download(job.storage_path)
        headers, rows = _open_rows(raw, job.filename)

        sample_rows: list[list[str]] = []
        for row in rows:
            if _is_blank(row):
                continue
            sample_rows.append([row[i] if i < len(row) else "" for i in range(len(headers))])
            if len(sample_rows) >= PREVIEW_ROW_LIMIT:
                break

        proposal = await run_agent(
            tenant_guid=tenant_guid,
            job_guid=job.guid,
            filename=job.filename,
            headers=headers,
            sample_rows=sample_rows,
        )
        return job, proposal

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

        # Only pay for the location lookup when the mapping actually targets it.
        known_location_codes: set[str] | None = None
        if "location_code" in confirmed_mapping.values():
            known_location_codes = set(
                (await self._location_guids_by_code(tenant_guid)).keys()
            )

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
            errors, warnings = _validate_row(
                values, seen_skus, existing_skus, known_location_codes
            )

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

    async def commit_import(
        self,
        job_guid: uuid.UUID,
        tenant_guid: uuid.UUID,
        approver_urn: str | None = None,
        approver_label: str | None = None,
    ) -> dict | None:
        """Step 3 — re-stream the file and write products + inventory.

        Stock with a valid `location_code` lands placed; everything else lands
        unlocated with a putaway task, as before. Once Postgres has committed, the
        same import is published to DataHub (raw upload entity, findings document,
        ownership, and the generated transform that carries the column-level
        lineage) — see `_publish_to_datahub`.
        """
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

        location_guids: dict[str, uuid.UUID] = {}
        if "location_code" in confirmed_mapping.values():
            location_guids = await self._location_guids_by_code(tenant_guid)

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
            errors, _ = _validate_row(values, seen_skus, existing_skus, set(location_guids))

            sku = values.get("sku", "").strip()
            if sku:
                seen_skus.add(sku)

            if errors:
                counters["skipped"] += 1
                continue

            batch.append(values)
            if len(batch) >= COMMIT_BATCH_SIZE:
                await self._flush_batch(
                    batch, tenant_guid, job.warehouse_guid, job.guid, counters, location_guids
                )
                batch = []

        if batch:
            await self._flush_batch(
                batch, tenant_guid, job.warehouse_guid, job.guid, counters, location_guids
            )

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

        # Everything below this line is metadata. The rows are already durable, so
        # nothing here may raise past this method or touch the session's
        # transaction state — see _publish_to_datahub.
        publish = await self._publish_to_datahub(
            job=job,
            tenant_guid=tenant_guid,
            headers=headers,
            mapping=confirmed_mapping,
            findings=findings,
            counters=counters,
            approver_urn=approver_urn,
            approver_label=approver_label,
        )
        counters["datahub"] = publish.as_findings()
        return counters

    async def _publish_to_datahub(
        self,
        *,
        job: DataImportJob,
        tenant_guid: uuid.UUID,
        headers: list[str],
        mapping: dict[str, str | None],
        findings: dict,
        counters: dict,
        approver_urn: str | None,
        approver_label: str | None,
    ) -> PublishResult:
        """Publish a committed import to DataHub without risking the committed rows.

        The catalog is a separate system with its own failure modes, and the
        Postgres transaction this service owns has already closed. So a DataHub
        outage becomes a recorded `status: "failed"` on the job, never an
        exception the router turns into a 5xx for an import that actually
        succeeded. The SDK is `requests`-based, hence the thread.

        Two writes happen here, in order: the raw upload entity and its findings
        document, then the code-generation step (agent_specifications.md §3) —
        the generated script, the transform's process entity, and the lineage
        routed through it. They fail independently, because "the upload is
        catalogued but the transform is not" is a different repair from either
        one failing alone.
        """
        try:
            result = await asyncio.to_thread(
                self.datahub.publish_import,
                tenant_guid=tenant_guid,
                job_guid=job.guid,
                filename=job.filename,
                headers=headers,
                mapping=mapping,
                findings=findings,
                counters=counters,
                approver_urn=approver_urn,
                approver_label=approver_label,
            )
        except Exception as exc:  # noqa: BLE001 - deliberately broad, see docstring
            logger.exception("DataHub publish failed for import job %s", job.guid)
            result = PublishResult(status="failed", error=f"{type(exc).__name__}: {exc}")

        codegen = await self._publish_generated_transform(
            job=job,
            tenant_guid=tenant_guid,
            mapping=mapping,
            findings=findings,
            counters=counters,
            approver_label=approver_label,
        )
        # The process entity is what carries the lineage now, so the edge counts
        # the wizard reports come from that step rather than from publish_import.
        result.lineage_edges = codegen.lineage_edges
        result.lineage_targets = codegen.lineage_targets
        result.codegen = codegen.as_findings()

        # Recording the outcome is itself best-effort: a second failure here must
        # not undo the first commit either.
        try:
            job.raw_dataset_urn = result.raw_dataset_urn or job.raw_dataset_urn
            job.generated_script_path = codegen.script_path or job.generated_script_path
            job.process_urn = codegen.process_urn or job.process_urn
            job.validation_findings = {**findings, "datahub": result.as_findings()}
            await self.db.commit()
        except Exception:  # noqa: BLE001
            logger.exception(
                "Could not record the DataHub publish outcome on job %s", job.guid
            )
            await self.db.rollback()

        return result

    async def _publish_generated_transform(
        self,
        *,
        job: DataImportJob,
        tenant_guid: uuid.UUID,
        mapping: dict[str, str | None],
        findings: dict,
        counters: dict,
        approver_label: str | None,
    ) -> CodegenResult:
        """Generate the transform script, store it, and register its process entity.

        Three steps that can each fail: rendering (pure, so effectively cannot),
        the storage upload, and the DataHub write. They share one `try` because
        the result carries whatever got as far as succeeding — a stored script
        with no process entity still has its path recorded on the job, which is
        what makes the failure recoverable rather than just visible.
        """
        label = approver_label or "the confirming user"
        script_path: str | None = None
        try:
            script = render_transform_script(
                tenant_guid=tenant_guid,
                job_guid=job.guid,
                filename=job.filename,
                mapping=mapping,
                findings=findings,
                counters=counters,
                approver_label=label,
            )
            path = script_object_path(tenant_guid, job.guid)
            await self.storage.upload(path, script.encode("utf-8"), SCRIPT_CONTENT_TYPE)
            script_path = path

            return await asyncio.to_thread(
                self.codegen.publish_process,
                tenant_guid=tenant_guid,
                job_guid=job.guid,
                filename=job.filename,
                mapping=mapping,
                script_path=path,
                confidence_scores=confirmed_confidence_scores(mapping),
                findings=findings,
                counters=counters,
                approver_label=label,
            )
        except Exception as exc:  # noqa: BLE001 - deliberately broad, see docstring
            logger.exception(
                "Code generation / process registration failed for import job %s",
                job.guid,
            )
            return CodegenResult(
                status="failed",
                script_path=script_path,
                error=f"{type(exc).__name__}: {exc}",
            )

    async def _location_guids_by_code(self, tenant_guid: uuid.UUID) -> dict[str, uuid.UUID]:
        """Every active bin code for the tenant, mapped to its guid.

        Loaded once per validate/commit rather than per row: a location code is a
        tenant-unique string, so this is the whole referential integrity check for
        `location_code` in one query.
        """
        result = await self.db.execute(
            select(WhLayoutNodeLocation.location_code, WhLayoutNodeLocation.guid).where(
                WhLayoutNodeLocation.tenant_guid == tenant_guid,
                WhLayoutNodeLocation.status == "active",
            )
        )
        return {code: guid for code, guid in result.all()}

    async def _flush_batch(
        self,
        batch: list[dict[str, str]],
        tenant_guid: uuid.UUID,
        warehouse_guid: uuid.UUID,
        job_guid: uuid.UUID,
        counters: dict[str, int],
        location_guids: dict[str, uuid.UUID] | None = None,
    ) -> None:
        """Upserts one batch of products and adds their inventory rows.

        Stock whose row supplied a bin code that resolves for this tenant is
        written already placed. Everything else is unlocated and gets a matching
        putaway task, so it surfaces on the Putaway tab instead of just existing
        silently.
        """
        location_guids = location_guids or {}
        skus = [values["sku"].strip() for values in batch]
        result = await self.db.execute(
            select(Product).where(Product.tenant_guid == tenant_guid, Product.sku.in_(skus))
        )
        products_by_sku = {product.sku: product for product in result.scalars()}

        pending: list[tuple[Product, int, uuid.UUID | None]] = []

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
            # An unrecognised code was already reported as a warning at validate
            # time; here it just means the stock lands unlocated.
            location_guid = location_guids.get(values.get("location_code", "").strip())
            pending.append((product, quantity, location_guid))

        # Flush so newly created products have their guids before inventory rows
        # reference them.
        await self.db.flush()

        unlocated_inventory: list[Inventory] = []
        for product, quantity, location_guid in pending:
            if quantity > 0:
                inventory = Inventory(
                    tenant_guid=tenant_guid,
                    product_guid=product.guid,
                    batch_guid=None,
                    layout_node_location_guid=location_guid,
                    quantity_on_hand=quantity,
                )
                self.db.add(inventory)
                # Stock that arrived with a known bin is already put away — it
                # needs no putaway task.
                if location_guid is None:
                    unlocated_inventory.append(inventory)

        # Flush so the new inventory rows have their guids before putaway tasks
        # link back to them.
        await self.db.flush()

        for inventory in unlocated_inventory:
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
