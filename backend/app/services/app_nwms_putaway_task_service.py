import uuid

from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.app_nwms_data_import_job_model import DataImportJob
from app.models.app_nwms_grn_item_model import GrnItem
from app.models.app_nwms_grn_model import Grn
from app.models.app_nwms_inventory_model import Inventory
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.schemas.app_nwms_putaway_task_schema import (
    PutawayTaskBoardItem,
    PutawayTaskCreate,
    PutawayTaskUpdate,
)


class PutawayTaskStateError(Exception):
    pass


class PutawayTaskService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _fetch_source_labels(
        self, tasks: list[PutawayTask], tenant_guid: uuid.UUID
    ) -> dict[uuid.UUID, str]:
        """Resolves a human-readable label per task, keyed by task guid.

        The label depends on `source` and `source_guid` together, so it's keyed
        by task guid rather than by source_guid alone.
        """
        upload_guids = [
            task.source_guid for task in tasks if task.source == "inventory_upload" and task.source_guid
        ]
        grn_item_guids = [
            task.source_guid for task in tasks if task.source == "grn_item" and task.source_guid
        ]

        filenames_by_job: dict[uuid.UUID, str] = {}
        if upload_guids:
            result = await self.db.execute(
                select(DataImportJob.guid, DataImportJob.filename).where(
                    DataImportJob.guid.in_(upload_guids), DataImportJob.tenant_guid == tenant_guid
                )
            )
            filenames_by_job = {row[0]: row[1] for row in result.all()}

        grn_numbers_by_item: dict[uuid.UUID, str] = {}
        if grn_item_guids:
            result = await self.db.execute(
                select(GrnItem.guid, Grn.grn_number)
                .join(Grn, GrnItem.grn_guid == Grn.guid)
                .where(GrnItem.guid.in_(grn_item_guids), GrnItem.tenant_guid == tenant_guid)
            )
            grn_numbers_by_item = {row[0]: row[1] for row in result.all()}

        labels: dict[uuid.UUID, str] = {}
        for task in tasks:
            if task.source == "inventory_upload" and task.source_guid in filenames_by_job:
                labels[task.guid] = f"Inventory Upload — {filenames_by_job[task.source_guid]}"
            elif task.source == "grn_item" and task.source_guid in grn_numbers_by_item:
                labels[task.guid] = f"GRN #{grn_numbers_by_item[task.source_guid]}"
        return labels

    def _apply_source_labels(
        self, tasks: list[PutawayTask], labels: dict[uuid.UUID, str]
    ) -> list[PutawayTask]:
        for task in tasks:
            task.source_label = labels.get(task.guid)
        return tasks

    async def get_by_guid(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> PutawayTask | None:
        result = await self.db.execute(
            select(PutawayTask).where(
                PutawayTask.guid == guid, PutawayTask.tenant_guid == tenant_guid
            )
        )
        task = result.scalar_one_or_none()
        if task is not None:
            labels = await self._fetch_source_labels([task], tenant_guid)
            self._apply_source_labels([task], labels)
        return task

    async def list_tasks(
        self,
        tenant_guid: uuid.UUID,
        warehouse_guid: uuid.UUID | None = None,
        status: str | None = None,
        source: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> tuple[list[PutawayTask], int]:
        query = select(PutawayTask).where(PutawayTask.tenant_guid == tenant_guid)
        count_query = select(func.count(PutawayTask.guid)).where(PutawayTask.tenant_guid == tenant_guid)

        if warehouse_guid:
            query = query.where(PutawayTask.warehouse_guid == warehouse_guid)
            count_query = count_query.where(PutawayTask.warehouse_guid == warehouse_guid)
        if status:
            query = query.where(PutawayTask.status == status)
            count_query = count_query.where(PutawayTask.status == status)
        if source:
            query = query.where(PutawayTask.source == source)
            count_query = count_query.where(PutawayTask.source == source)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        result = await self.db.execute(
            query.order_by(PutawayTask.created_date.desc()).offset(skip).limit(limit)
        )
        tasks = list(result.scalars())

        labels = await self._fetch_source_labels(tasks, tenant_guid)
        self._apply_source_labels(tasks, labels)

        return tasks, total

    async def get_board(
        self,
        tenant_guid: uuid.UUID,
        warehouse_guid: uuid.UUID | None = None,
        source: str | None = None,
        search: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> dict:
        """Returns one page of board rows plus whole-result-set status counts.

        Product and location display fields are joined in so the board doesn't
        have to resolve them per row. The counts cover every task matching the
        filters, not just the current page.
        """
        SuggestedLoc = aliased(WhLayoutNodeLocation)
        ConfirmedLoc = aliased(WhLayoutNodeLocation)

        def apply_filters(stmt):
            stmt = stmt.where(PutawayTask.tenant_guid == tenant_guid)
            if warehouse_guid:
                stmt = stmt.where(PutawayTask.warehouse_guid == warehouse_guid)
            if source:
                stmt = stmt.where(PutawayTask.source == source)
            if search:
                pattern = f"%{search}%"
                stmt = stmt.where(
                    or_(Product.sku.ilike(pattern), Product.name.ilike(pattern))
                )
            return stmt

        query = (
            apply_filters(
                select(
                    PutawayTask,
                    Product.sku,
                    Product.name,
                    SuggestedLoc.location_code,
                    ConfirmedLoc.location_code,
                )
                .join(Product, Product.guid == PutawayTask.product_guid)
                .outerjoin(SuggestedLoc, SuggestedLoc.guid == PutawayTask.suggested_location_guid)
                .outerjoin(ConfirmedLoc, ConfirmedLoc.guid == PutawayTask.confirmed_location_guid)
            )
            .order_by(PutawayTask.created_date.desc())
            .offset(skip)
            .limit(limit)
        )

        # All four tallies come back on a single row via FILTER, so no GROUP BY
        # and no second round trip. Product is joined unconditionally to keep
        # the counts over exactly the same row set as the page above.
        counts_query = apply_filters(
            select(
                func.count().label("total"),
                func.count().filter(PutawayTask.status == "pending").label("unallocated"),
                func.count().filter(PutawayTask.status == "allocated").label("pending_placement"),
                func.count()
                .filter(PutawayTask.status.in_(["stored", "completed"]))
                .label("placed"),
            )
            .select_from(PutawayTask)
            .join(Product, Product.guid == PutawayTask.product_guid)
        )

        result = await self.db.execute(query)
        rows = result.all()
        tasks = [row[0] for row in rows]

        labels = await self._fetch_source_labels(tasks, tenant_guid)
        self._apply_source_labels(tasks, labels)

        counts_result = await self.db.execute(counts_query)
        counts_row = counts_result.one()

        items = [
            PutawayTaskBoardItem(
                guid=task.guid,
                tenant_guid=task.tenant_guid,
                warehouse_guid=task.warehouse_guid,
                product_guid=task.product_guid,
                batch_guid=task.batch_guid,
                inventory_guid=task.inventory_guid,
                source=task.source,
                source_guid=task.source_guid,
                source_label=task.source_label,
                quantity=task.quantity,
                suggested_location_guid=task.suggested_location_guid,
                confirmed_location_guid=task.confirmed_location_guid,
                ai_confidence=task.ai_confidence,
                ai_allocation_rationale=task.ai_allocation_rationale,
                status=task.status,
                assigned_user_guid=task.assigned_user_guid,
                created_date=task.created_date,
                updated_date=task.updated_date,
                product_sku=product_sku,
                product_name=product_name,
                suggested_location_code=suggested_location_code,
                confirmed_location_code=confirmed_location_code,
            )
            for (
                task,
                product_sku,
                product_name,
                suggested_location_code,
                confirmed_location_code,
            ) in rows
        ]

        return {
            "items": items,
            "total": counts_row.total,
            "counts": {
                "total": counts_row.total,
                "unallocated": counts_row.unallocated,
                "pending_placement": counts_row.pending_placement,
                "placed": counts_row.placed,
            },
        }

    async def create(self, payload: PutawayTaskCreate, tenant_guid: uuid.UUID) -> PutawayTask:
        task = PutawayTask(
            tenant_guid=tenant_guid,
            warehouse_guid=payload.warehouse_guid,
            product_guid=payload.product_guid,
            batch_guid=payload.batch_guid,
            inventory_guid=payload.inventory_guid,
            source=payload.source,
            source_guid=payload.source_guid,
            quantity=payload.quantity,
            suggested_location_guid=payload.suggested_location_guid,
            confirmed_location_guid=payload.confirmed_location_guid,
            ai_confidence=payload.ai_confidence,
            ai_allocation_rationale=payload.ai_allocation_rationale,
            status="pending",
            assigned_user_guid=payload.assigned_user_guid,
        )
        self.db.add(task)
        await self.db.commit()
        await self.db.refresh(task)
        return task

    async def update(self, guid: uuid.UUID, tenant_guid: uuid.UUID, payload: PutawayTaskUpdate) -> PutawayTask | None:
        task = await self.get_by_guid(guid, tenant_guid)
        if task is None:
            return None

        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(task, field, value)

        await self.db.commit()
        await self.db.refresh(task)
        return task

    async def delete(self, guid: uuid.UUID, tenant_guid: uuid.UUID) -> bool:
        task = await self.get_by_guid(guid, tenant_guid)
        if task is None:
            return False
        await self.db.delete(task)
        await self.db.commit()
        return True

    async def confirm_placement(
        self,
        task_guid: uuid.UUID,
        tenant_guid: uuid.UUID,
        current_user_guid: uuid.UUID,
        location_guid_override: uuid.UUID | None = None,
    ) -> PutawayTask | None:
        """Marks a task's location as physically confirmed and locates the stock.

        Writes across two tables in one transaction: the task moves to 'stored',
        and the inventory it represents gains its confirmed location.
        """
        task = await self.get_by_guid(task_guid, tenant_guid)
        if task is None:
            return None

        if task.status != "allocated":
            raise PutawayTaskStateError(
                f"Putaway task must be in 'allocated' status to confirm placement (currently '{task.status}')"
            )

        confirmed_location = location_guid_override or task.suggested_location_guid
        if confirmed_location is None:
            raise PutawayTaskStateError(
                "Putaway task has no suggested location — provide location_guid to confirm placement"
            )

        if task.inventory_guid is not None:
            # Primary path: move the specific unlocated row this task represents,
            # rather than creating a second row for stock that already exists.
            result = await self.db.execute(
                select(Inventory).where(
                    Inventory.guid == task.inventory_guid,
                    Inventory.tenant_guid == tenant_guid,
                )
            )
            inventory = result.scalar_one_or_none()
            if inventory is None:
                raise PutawayTaskStateError(
                    "Putaway task references an inventory row that no longer exists"
                )
            inventory.layout_node_location_guid = confirmed_location
        else:
            # Fallback for tasks created before the inventory linkage existed, or
            # created manually: record the stock as located at the confirmed spot.
            self.db.add(
                Inventory(
                    tenant_guid=tenant_guid,
                    product_guid=task.product_guid,
                    batch_guid=task.batch_guid,
                    layout_node_location_guid=confirmed_location,
                    quantity_on_hand=task.quantity,
                )
            )

        task.confirmed_location_guid = confirmed_location
        task.status = "stored"
        # Audit trail of who confirmed the physical placement — never overwrite an
        # existing assignee.
        if task.assigned_user_guid is None:
            task.assigned_user_guid = current_user_guid

        await self.db.commit()
        await self.db.refresh(task)
        return task
