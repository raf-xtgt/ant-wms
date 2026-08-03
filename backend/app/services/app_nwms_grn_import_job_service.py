import asyncio
import logging
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_grn_import_job_model import GrnImportJob
from app.models.app_nwms_grn_item_model import GrnItem
from app.models.app_nwms_grn_model import Grn
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_purchase_order_model import PurchaseOrder
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.schemas.app_nwms_grn_import_job_schema import (
    CANONICAL_FIELDS,
    REQUIRED_CANONICAL_FIELDS,
)
from app.services.app_nwms_grn_service import (
    GrnPurchaseOrderMissingError,
    GrnService,
)
from app.services.datahub_grn_import_publisher import (
    DataHubGrnImportPublisher,
    GrnPublishResult,
)
from app.services.datahub_procurement_publisher import DataHubProcurementPublisher
from app.services.file_row_streaming import (
    EmptyFileError,
    UnsupportedFileTypeError,
    content_type_for,
    has_supported_suffix,
    is_blank,
    open_rows,
)
from app.services.purchase_order_matching_service import (
    MatchOutcome,
    PurchaseOrderMatchingService,
)
from app.services.storage_service import StorageService, build_object_path

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.agents.data_engineer.grn_propose_mapping import GrnMappingProposal

logger = logging.getLogger(__name__)

# Re-exported so the router can map every failure mode from one import.
# GrnPurchaseOrderMissingError is deliberately GrnService's own class rather than
# a second one meaning the same thing: an unresolvable PO link is the same
# failure on the manual path and the upload path, and both routers answer 409.
__all__ = [
    "GrnImportJobService",
    "EmptyFileError",
    "GrnImportJobStateError",
    "GrnPurchaseOrderMissingError",
    "InvalidMappingError",
    "UnsupportedFileTypeError",
]

PREVIEW_ROW_LIMIT = 20
MAX_REPORTED_ISSUES = 50
MAX_REPORTED_UNKNOWN_SKUS = 200

# How many of the tenant's existing SKUs the mapping agent is shown, as context
# for its create-or-skip judgement on an unfamiliar code.
KNOWN_SKU_SAMPLE = 60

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

    Depends on GrnService for numbering and downstream-record creation, and on
    PurchaseOrderMatchingService for the same 2-way match `GrnService.finalize()`
    runs. Those dependencies are one-directional by design: GrnService knows
    nothing about imports, so the manual GRN flow and the bulk flow can never
    diverge on what "a finalized GRN" means.

    That claim now covers matching too, which it did not until this service grew
    a `po_guid`. Before then the sentence was true only of numbering and
    downstream records: `commit_import()` had no way to express a linked PO, so
    it always ran `create_downstream_records()` over the full, unmatched line
    list, and a receiving exception that the manual path would have held back
    silently became stock. The two flows now gate on the identical
    `outcome.eligible_items`.
    """

    def __init__(
        self,
        db: AsyncSession,
        storage: StorageService | None = None,
        matching: PurchaseOrderMatchingService | None = None,
        procurement: DataHubProcurementPublisher | None = None,
        datahub: DataHubGrnImportPublisher | None = None,
    ) -> None:
        self.db = db
        self.storage = storage or StorageService()
        self.grn_service = GrnService(db)
        # Constructed eagerly but connecting lazily, exactly as GrnService builds
        # its own — that is what lets a test inject a fake without patching
        # module globals.
        self.matching = matching or PurchaseOrderMatchingService(db)
        self.procurement = procurement or DataHubProcurementPublisher()
        self.datahub = datahub or DataHubGrnImportPublisher()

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

    async def _resolve_po_number(
        self, po_number: str, tenant_guid: uuid.UUID
    ) -> PurchaseOrder:
        """Resolve the PO the operator named, refusing the upload if it misses.

        Raises the same `GrnPurchaseOrderMissingError` that
        `GrnService._load_purchase_order()` raises when a manual GRN's linked PO
        cannot be resolved, and for the same reason: quietly dropping the link
        would receive every line unmatched, which is indistinguishable in the
        resulting data from a legitimate off-PO receipt. A typo'd PO number would
        become stock that nobody ever reconciles.
        """
        result = await self.db.execute(
            select(PurchaseOrder).where(
                PurchaseOrder.tenant_guid == tenant_guid,
                PurchaseOrder.po_number == po_number,
            )
        )
        po = result.scalar_one_or_none()
        if po is None:
            raise GrnPurchaseOrderMissingError(
                f"Purchase order '{po_number}' was not found for this tenant"
            )
        return po

    async def upload_and_preview(
        self,
        filename: str,
        content: bytes,
        warehouse_guid: uuid.UUID,
        tenant_guid: uuid.UUID,
        uploaded_by: uuid.UUID | None = None,
        po_number: str | None = None,
    ) -> tuple[GrnImportJob, list[str], list[list[str]]]:
        """Step 1 — persist the raw file to storage and return a column preview.

        A supplied `po_number` is resolved *before* anything is created, so an
        unresolvable one leaves no job row and no stored file behind — the upload
        simply did not happen, rather than half-happening in an unlinked state
        the operator would have to notice and undo.
        """
        if not has_supported_suffix(filename):
            raise UnsupportedFileTypeError("Only .csv and .xlsx files are supported")
        if not content:
            raise EmptyFileError("Uploaded file is empty")

        po: PurchaseOrder | None = None
        if po_number and po_number.strip():
            po = await self._resolve_po_number(po_number.strip(), tenant_guid)

        job = GrnImportJob(
            tenant_guid=tenant_guid,
            uploaded_by=uploaded_by,
            warehouse_guid=warehouse_guid,
            po_guid=po.guid if po is not None else None,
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
        return job, headers, self._preview_rows(headers, rows)

    async def propose_mapping(
        self, job_guid: uuid.UUID, tenant_guid: uuid.UUID
    ) -> tuple[GrnImportJob, "GrnMappingProposal"] | None:
        """Ask the GRN Data Engineer Agent what this file's columns mean.

        Reads nothing but the already-staged file and writes nothing at all — the
        proposal exists to pre-fill the mapping step, and `/validate` and
        `/commit` still own everything that gets persisted.

        When the job has a linked PO the agent is asked for the column mapping
        only. The unknown-SKU question is already answered deterministically
        there — a received SKU that is not on the PO becomes a
        `receiving_exception` and never becomes stock, whatever anyone proposes —
        so asking a model to weigh in produces output the wizard would have to
        discard.
        """
        # Imported here rather than at module scope: the ADK runtime is heavy, and
        # the import wizard's other steps have no business paying for it.
        from app.agents.data_engineer.grn_propose_mapping import (
            propose_grn_mapping as run_agent,
        )

        job = await self.get_by_guid(job_guid, tenant_guid)
        if job is None:
            return None
        if not job.storage_path:
            raise GrnImportJobStateError("Import job has no stored file to map")
        if job.status == "committed":
            raise GrnImportJobStateError("Import job has already been committed")

        raw = await self.storage.download(job.storage_path)
        headers, rows = open_rows(raw, job.filename)
        sample_rows = self._preview_rows(headers, rows)

        po_number: str | None = None
        if job.po_guid is not None:
            po = await self.grn_service._load_purchase_order(job.po_guid, tenant_guid)
            po_number = po.po_number

        known_skus: list[str] = []
        total_known = 0
        if po_number is None:
            all_skus = sorted(await self._product_guids_by_sku(tenant_guid))
            total_known = len(all_skus)
            known_skus = all_skus[:KNOWN_SKU_SAMPLE]

        proposal = await run_agent(
            tenant_guid=tenant_guid,
            job_guid=job.guid,
            filename=job.filename,
            headers=headers,
            sample_rows=sample_rows,
            po_number=po_number,
            known_skus=known_skus,
            total_known_skus=total_known,
        )

        if po_number is None:
            await self._attach_unknown_sku_rows(
                proposal, job=job, tenant_guid=tenant_guid, raw=raw
            )
        else:
            # Belt and braces. The agent layer already refuses to produce these
            # for a PO-linked job — a different instruction, and a parser that
            # discards them anyway — but the guarantee the wizard depends on is
            # "a PO-linked job never offers an unknown-SKU choice", and that
            # belongs at the boundary that knows about the PO.
            proposal.unknown_sku_proposals = []
        return job, proposal

    @staticmethod
    def _preview_rows(headers: list[str], rows) -> list[list[str]]:
        sample_rows: list[list[str]] = []
        for row in rows:
            if is_blank(row):
                continue
            sample_rows.append([row[i] if i < len(row) else "" for i in range(len(headers))])
            if len(sample_rows) >= PREVIEW_ROW_LIMIT:
                break
        return sample_rows

    async def _attach_unknown_sku_rows(
        self,
        proposal: "GrnMappingProposal",
        *,
        job: GrnImportJob,
        tenant_guid: uuid.UUID,
        raw: bytes,
    ) -> None:
        """Turn per-SKU recommendations into the row-keyed map /commit accepts.

        The split of labour is the point. Which SKUs are actually unknown is a
        Postgres fact, so it is settled here by streaming the file through the
        *proposed* mapping with exactly the checks `/validate` uses — the row
        numbers therefore line up with the ones `/validate` will report. What to
        *do* about an unknown SKU is a judgement, so that half stays the agent's.

        Any SKU the agent named that turns out to resolve is dropped: a
        recommendation to create a product that already exists is not a
        near-miss, it means the agent was reasoning about a SKU the file does not
        contain.
        """
        if not proposal.unknown_sku_proposals:
            return

        # A fresh iterator, not the one the preview consumed: `open_rows` streams
        # lazily, so the caller's is already at end-of-file by now.
        headers, rows = open_rows(raw, job.filename)

        try:
            mapping = _normalise_mapping(proposal.as_mapping_json(), headers)
        except InvalidMappingError:
            # The proposal is not yet a usable mapping — a human still has to fix
            # it, and the row numbers under a mapping nobody will confirm would
            # be misleading rather than helpful.
            logger.info(
                "Skipping unknown-SKU row expansion for job %s: the proposed "
                "mapping is not valid on its own",
                job.guid,
            )
            proposal.unknown_sku_proposals = []
            return

        known_skus = set(await self._product_guids_by_sku(tenant_guid))
        known_location_codes = set(
            await self._location_guids_by_code(tenant_guid, job.warehouse_guid)
        )

        rows_by_sku: dict[str, list[int]] = {}
        collected = 0
        for index, row in enumerate(rows):
            if is_blank(row):
                continue
            values = _map_row(headers, row, mapping)
            _errors, _warnings, unknown_sku = _validate_row(
                values, known_skus, known_location_codes
            )
            if not unknown_sku or collected >= MAX_REPORTED_UNKNOWN_SKUS:
                continue
            rows_by_sku.setdefault(unknown_sku, []).append(index + 2)
            collected += 1

        kept = []
        for item in proposal.unknown_sku_proposals:
            found = rows_by_sku.get(item.sku)
            if not found:
                logger.warning(
                    "Dropping unknown-SKU proposal for %r on job %s: no unresolved "
                    "row in the file carries it",
                    item.sku,
                    job.guid,
                )
                continue
            item.rows = found
            kept.append(item)
        proposal.unknown_sku_proposals = kept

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
        approver_urn: str | None = None,
        approver_label: str | None = None,
    ) -> dict | None:
        """Step 3 — re-stream the file into one finalized GRN plus its downstream rows.

        The GRN skips Draft entirely: a bulk upload is an already-agreed receipt,
        so there is no line-editing phase to protect.

        When the job has a linked PO the 2-way match runs here, between the flush
        that gives every line a guid and the call that turns lines into stock.
        That placement is what satisfies "matching runs before putaway planning":
        `create_downstream_records()` is the *only* place a `PutawayTask` is ever
        created, and it now only ever sees `outcome.eligible_items`. A
        `receiving_exception` line structurally never has a task to plan against,
        so nothing downstream has to separately enforce the ordering.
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

        outcome: MatchOutcome | None = None
        po_number: str | None = None
        if job.po_guid is not None:
            # Reuses GrnService's own loader rather than re-querying: a PO that
            # has since moved out of this tenant must fail the commit here for the
            # same reason it fails a manual finalize.
            po = await self.grn_service._load_purchase_order(job.po_guid, tenant_guid)
            po_number = po.po_number
            outcome = await self.matching.match_grn_items(grn, items, po)
            downstream_items = outcome.eligible_items
        else:
            downstream_items = items

        await self.grn_service.create_downstream_records(grn, downstream_items)

        findings = dict(job.validation_findings or {})
        findings.update(
            {
                "items_created": len(items),
                "products_created": products_created,
                "skipped_count": skipped_count,
            }
        )
        match_summary = (
            {
                "matched_count": outcome.matched_count,
                "variance_count": outcome.variance_count,
                "exception_count": outcome.exception_count,
                "po_status": outcome.po_status,
            }
            if outcome is not None
            else None
        )
        if match_summary is not None:
            findings["match_summary"] = match_summary

        job.validation_findings = findings
        job.status = "committed"
        job.grn_guid = grn.guid

        # One commit for the GRN, its lines, the match outcome, the downstream
        # inventory/putaway rows and the job's own state — a half-imported GRN is
        # not a recoverable thing, receiving exceptions included.
        await self.db.commit()
        await self.db.refresh(grn)

        result = {
            "grn_guid": grn.guid,
            "grn_number": grn.grn_number,
            "items_created": len(items),
            "products_created": products_created,
            "skipped_count": skipped_count,
            "match_summary": match_summary,
        }

        # Everything below this line is metadata. The rows are already durable, so
        # nothing here may raise past this method — see the two publish helpers.
        if outcome is not None:
            await self._publish_match_to_datahub(tenant_guid, outcome)

        publish = await self._publish_import_to_datahub(
            job=job,
            tenant_guid=tenant_guid,
            grn=grn,
            headers=headers,
            mapping=confirmed_mapping,
            findings=findings,
            counters=result,
            po_number=po_number,
            match_summary=match_summary,
            approver_urn=approver_urn,
            approver_label=approver_label,
        )
        result["datahub"] = publish.as_findings()
        return result

    async def _publish_match_to_datahub(
        self, tenant_guid: uuid.UUID, outcome: MatchOutcome
    ) -> None:
        """Publish each processed line's tag and lineage edge, best-effort.

        Byte-for-byte the reasoning of `GrnService._publish_match_to_datahub()`,
        because it is the same assertion about the same lines: after the Postgres
        commit, non-fatal, and off the event loop because the DataHub SDK is
        `requests`-based. A GMS outage becomes a logged warning, never a 5xx for
        goods that are physically on the floor.
        """
        for match in outcome.results:
            try:
                published = await asyncio.to_thread(
                    self.procurement.publish_match_result,
                    tenant_guid=tenant_guid,
                    sku=match.sku,
                    product_name=match.product_name,
                    match_status=match.match_status,
                    grn_item_guid=match.grn_item_guid,
                    matched_po_item_guid=match.matched_po_item_guid,
                )
            except Exception as exc:  # noqa: BLE001 - deliberately broad, see docstring
                logger.warning(
                    "DataHub publish failed for imported GRN item %s: %s",
                    match.grn_item_guid,
                    exc,
                )
                continue
            if published.status == "failed":
                logger.warning(
                    "DataHub publish reported failure for imported GRN item %s: %s",
                    match.grn_item_guid,
                    published.error,
                )

    async def _publish_import_to_datahub(
        self,
        *,
        job: GrnImportJob,
        tenant_guid: uuid.UUID,
        grn: Grn,
        headers: list[str],
        mapping: dict[str, str | None],
        findings: dict,
        counters: dict,
        po_number: str | None,
        match_summary: dict | None,
        approver_urn: str | None,
        approver_label: str | None,
    ) -> GrnPublishResult:
        """Publish the committed import to DataHub without risking the committed rows.

        Same contract as the inventory import's publish step: the catalog is a
        separate system with its own failure modes and the Postgres transaction
        has already closed, so an outage becomes a recorded `status: "failed"` on
        the job rather than an exception the router turns into a 5xx for a GRN
        that actually landed.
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
                grn_number=grn.grn_number,
                po_number=po_number,
                match_summary=match_summary,
                approver_urn=approver_urn,
                approver_label=approver_label,
            )
        except Exception as exc:  # noqa: BLE001 - deliberately broad, see docstring
            logger.exception("DataHub publish failed for GRN import job %s", job.guid)
            result = GrnPublishResult(
                status="failed", error=f"{type(exc).__name__}: {exc}"
            )

        # Recording the outcome is itself best-effort: a second failure here must
        # not undo the first commit either.
        try:
            job.validation_findings = {**findings, "datahub": result.as_findings()}
            await self.db.commit()
        except Exception:  # noqa: BLE001
            logger.exception(
                "Could not record the DataHub publish outcome on GRN import job %s",
                job.guid,
            )
            await self.db.rollback()

        return result
