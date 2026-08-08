import asyncio
import uuid
from dataclasses import dataclass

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
from app.models.app_nwms_wh_layout_node_model import WhLayoutNode
from app.schemas.app_nwms_putaway_task_schema import (
    PutawayTaskBoardItem,
    PutawayTaskCreate,
    PutawayTaskUpdate,
)


# How many tasks one batch suggest-pending call will plan. Each one costs an LLM
# round trip inside the request, so this caps how long the upload wizard's
# success screen can be left waiting. See PRD FR-3.5.12. Lowered from 25 to 11
# after a real run tripped Vertex AI's per-minute quota (429 RESOURCE_EXHAUSTED)
# — a burst this size was already more than the project's default quota allows,
# on top of whatever the Data Engineer Agent's own call just used.
SUGGEST_PENDING_MAX_TASKS = 11

# Gap between each task's LLM rationale call, so a batch reads as a slow trickle
# against Vertex AI's per-minute quota rather than a single burst. Spent only
# between tasks — never before the first or after the last — so a small batch
# pays nothing extra.
SUGGEST_PENDING_TASK_DELAY_SECONDS = 5.0


@dataclass(frozen=True)
class PendingSuggestion:
    """One successful batch suggestion, detached from the ORM.

    The batch loop rolls back on a per-task failure, and `Session.rollback()`
    expires every mapped attribute on every instance the session is holding —
    including tasks that already succeeded. Carrying the `PutawayTask` itself out
    of the loop would mean the caller reads expired columns and trips
    `MissingGreenlet`. A plain UUID plus the two unmapped transients the service
    attaches survive that untouched.
    """

    task_guid: uuid.UUID
    # LocationSuggestion from app.agents.putaway_planner — untyped here to keep
    # the agent package out of this module's import graph.
    suggestion: object | None
    # PutawayPublishResult from app.services.datahub_putaway_publisher.
    publish: object | None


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

    # ------------------------------------------------------------------
    # Putaway Planner Agent — suggest-location
    # ------------------------------------------------------------------

    async def suggest_location(
        self,
        task_guid: uuid.UUID,
        tenant_guid: uuid.UUID,
        datahub_publisher=None,
    ) -> PutawayTask | None:
        """Run the Putaway Planner Agent on a single pending task.

        1. Load the task + product + warehouse context.
        2. Read the product's demand tag from DataHub (via the publisher).
        3. Score all active candidate locations in the warehouse.
        4. Persist suggested_location_guid / ai_confidence / ai_allocation_rationale.
        5. Mirror onto the linked GrnItem if source == 'grn_item'.
        6. Publish the rationale document to DataHub.

        Status stays 'pending' — this pre-fills the Assign Location modal,
        it doesn't bypass the human confirmation checkpoint.
        """
        from app.agents.putaway_planner import suggest_location as run_agent
        from app.agents.putaway_planner.suggest_location import ScoringInputs
        from app.services.datahub_putaway_publisher import (
            DataHubPutawayPublisher,
            PutawayPublishResult,
        )

        task = await self.get_by_guid(task_guid, tenant_guid)
        if task is None:
            return None

        if task.status != "pending":
            raise PutawayTaskStateError(
                f"Putaway task must be in 'pending' status to suggest a location "
                f"(currently '{task.status}')"
            )

        # Load the product for its SKU and name.
        product_result = await self.db.execute(
            select(Product).where(
                Product.guid == task.product_guid,
                Product.tenant_guid == tenant_guid,
            )
        )
        product = product_result.scalar_one_or_none()
        if product is None:
            raise PutawayTaskStateError("Putaway task references a product that no longer exists")

        # -- Step 2: read demand tag from DataHub ----------------------------
        publisher = datahub_publisher or DataHubPutawayPublisher()
        demand_tag = publisher.read_demand_tag(tenant_guid, product.sku)

        # -- Step 3: load candidate locations + dispatch points ---------------
        # All active locations in this warehouse, joined to their parent node for (x, y).
        candidates_query = (
            select(
                WhLayoutNodeLocation.guid,
                WhLayoutNodeLocation.location_code,
                WhLayoutNode.x,
                WhLayoutNode.y,
            )
            .join(WhLayoutNode, WhLayoutNodeLocation.layout_node_guid == WhLayoutNode.guid)
            .where(
                WhLayoutNodeLocation.tenant_guid == tenant_guid,
                WhLayoutNode.warehouse_guid == task.warehouse_guid,
                WhLayoutNodeLocation.status == "active",
                WhLayoutNode.category == "storage",
            )
        )
        candidates_result = await self.db.execute(candidates_query)
        candidates = [
            (row[0], row[1], row[2], row[3])
            for row in candidates_result.all()
        ]

        if not candidates:
            raise PutawayTaskStateError(
                "No active storage locations in this warehouse to suggest from"
            )

        # Dispatch points: all shipping/packing-station nodes in this warehouse.
        dispatch_query = (
            select(WhLayoutNode.x, WhLayoutNode.y)
            .where(
                WhLayoutNode.warehouse_guid == task.warehouse_guid,
                WhLayoutNode.tenant_guid == tenant_guid,
                WhLayoutNode.type.in_(("shipping", "packing-station")),
            )
        )
        dispatch_result = await self.db.execute(dispatch_query)
        dispatch_points = [(row[0], row[1]) for row in dispatch_result.all()]

        # Locations already holding this product (for consolidation bonus).
        existing_locs_query = (
            select(Inventory.layout_node_location_guid)
            .where(
                Inventory.product_guid == task.product_guid,
                Inventory.tenant_guid == tenant_guid,
                Inventory.layout_node_location_guid.isnot(None),
            )
        )
        existing_locs_result = await self.db.execute(existing_locs_query)
        locations_with_product = set(existing_locs_result.scalars().all())

        # -- Run the agent scoring + LLM narration ---------------------------
        inputs = ScoringInputs(
            candidates=candidates,
            dispatch_points=dispatch_points,
            locations_with_same_product=locations_with_product,
            demand_tag=demand_tag,
        )

        suggestion = await run_agent(inputs=inputs, product_sku=product.sku)
        if suggestion is None:
            raise PutawayTaskStateError("Agent could not produce a suggestion")

        # -- Step 5: persist to Postgres -------------------------------------
        task.suggested_location_guid = suggestion.location_guid
        task.ai_confidence = round(suggestion.confidence * 100, 2)  # stored as 0–100 per schema
        task.ai_allocation_rationale = suggestion.rationale

        # Mirror onto the linked GrnItem if this task came from a GRN.
        if task.source == "grn_item" and task.source_guid is not None:
            grn_item_result = await self.db.execute(
                select(GrnItem).where(
                    GrnItem.guid == task.source_guid,
                    GrnItem.tenant_guid == tenant_guid,
                )
            )
            grn_item = grn_item_result.scalar_one_or_none()
            if grn_item is not None:
                grn_item.target_location_guid = suggestion.location_guid
                grn_item.ai_confidence = round(suggestion.confidence * 100, 2)
                grn_item.ai_allocation_rationale = suggestion.rationale

        await self.db.commit()
        await self.db.refresh(task)

        # -- Step 6: publish rationale to DataHub (non-blocking) -------------
        # A DataHub failure here is recorded but never fails the endpoint.
        try:
            publish_result = publisher.publish_rationale(
                tenant_guid=tenant_guid,
                sku=product.sku,
                product_name=product.name,
                location_code=suggestion.location_code,
                confidence=suggestion.confidence,
                rationale=suggestion.rationale,
                pick_path_cost=suggestion.pick_path_cost,
                demand_tag=suggestion.demand_tag,
                consolidation=suggestion.consolidation,
                task_guid=task_guid,
            )
        except Exception as exc:
            publish_result = PutawayPublishResult(
                status="failed", error=f"{type(exc).__name__}: {exc}"
            )

        # Attach transient attributes for the router to include in the response
        # (same pattern as source_label — not a persisted column). `suggestion`
        # carries pick_path_cost / demand_tag / consolidation / candidates_evaluated,
        # which only exist on the agent's output, not on the PutawayTask row itself.
        task._datahub_publish = publish_result  # type: ignore[attr-defined]
        task._suggestion = suggestion  # type: ignore[attr-defined]

        return task

    async def suggest_pending_locations(
        self,
        tenant_guid: uuid.UUID,
        limit: int = SUGGEST_PENDING_MAX_TASKS,
    ) -> tuple[list["PendingSuggestion"], list[dict]]:
        """Run the Putaway Planner Agent over every pending, unsuggested task.

        Fired automatically after an inventory/GRN upload so the Data Engineer
        Agent hands straight off to the Putaway Planner without a per-task click.

        Deliberately sequential and blocking — no queue, no background task.
        Every `suggest_location()` call makes one LLM call for its rationale, so
        this is only viable at small scale; `limit` is the guard that keeps a
        large upload from hanging the request past the tunnel's timeout. Tasks
        past the cap stay pending + unsuggested and are still reachable one at a
        time from the Assign Location modal. Converting this to a background
        process is deferred — see PRD FR-3.5.12.

        A `SUGGEST_PENDING_TASK_DELAY_SECONDS` gap is spent between tasks (not
        before the first or after the last) so the batch's LLM calls trickle
        against Vertex AI's per-minute quota instead of bursting it — a burst is
        what tripped a real 429 RESOURCE_EXHAUSTED here, on top of whatever
        quota the Data Engineer Agent's own call had just used. A 429 (or any
        other rationale failure) isn't a batch failure either way:
        `suggest_location()` falls back to a deterministic rationale string per
        task, so the suggestion itself still lands — only the prose degrades.

        **Not atomic.** Each task commits on its own, so the tasks that already
        succeeded stay committed even when a later one fails.

        Returns (suggestions, failures) where each failure is
        {"task_guid": str, "error": str}.
        """
        from app.services.datahub_putaway_publisher import DataHubPutawayPublisher

        # Guids only, not whole rows: `suggest_location()` re-loads each task by
        # guid anyway, and a mid-loop `rollback()` expires every instance the
        # session is holding — so there is nothing to gain from carrying loaded
        # rows across the loop.
        #
        # The `suggested_location_guid IS NULL` filter is load-bearing.
        # `suggest_location()` only rejects on `status != "pending"`, so without
        # it every already-suggested-but-unconfirmed task would be re-planned —
        # a fresh LLM call each — on every subsequent upload.
        #
        # Oldest first, unlike list_tasks/get_board — this is a work queue, not a
        # display list. `guid` breaks the tie because `created_date` is a
        # server default: Postgres `now()` is transaction start time, so every
        # task an import creates in one transaction shares a timestamp to the
        # microsecond, and without the tiebreaker the cap would take an
        # arbitrary subset.
        guids_result = await self.db.execute(
            select(PutawayTask.guid)
            .where(
                PutawayTask.tenant_guid == tenant_guid,
                PutawayTask.status == "pending",
                PutawayTask.suggested_location_guid.is_(None),
            )
            .order_by(PutawayTask.created_date.asc(), PutawayTask.guid.asc())
            .limit(limit)
        )
        task_guids = list(guids_result.scalars().all())

        # One publisher for the whole batch — its __init__ is lazy, so this
        # amortizes the GMS client build across every task instead of rebuilding
        # it per call.
        publisher = DataHubPutawayPublisher()

        suggestions: list[PendingSuggestion] = []
        failed: list[dict] = []

        for i, task_guid in enumerate(task_guids):
            if i > 0:
                await asyncio.sleep(SUGGEST_PENDING_TASK_DELAY_SECONDS)
            try:
                task = await self.suggest_location(task_guid, tenant_guid, publisher)
            except Exception as exc:
                # This endpoint fires automatically after every upload, so one
                # bad task must never take down the wizard's success screen.
                #
                # Roll back unconditionally. The three reachable raise sites in
                # suggest_location() all fire before any mutation, but a DBAPI
                # error between the mutation and the commit leaves the session
                # dirty AND the connection in a failed-transaction state — every
                # later statement would then raise PendingRollbackError, turning
                # one bad task into a failed batch. There's no reliable way to
                # tell the two apart, and rolling back a clean read is harmless.
                await self.db.rollback()
                failed.append({"task_guid": str(task_guid), "error": str(exc)})
                continue

            if task is None:
                # Deleted between the guid snapshot and now.
                failed.append({"task_guid": str(task_guid), "error": "Putaway task not found"})
                continue

            # Snapshot now, while the task is still readable. A later iteration's
            # rollback expires every mapped attribute on every instance in the
            # session — including this one — and reading an expired column from a
            # plain coroutine fires an implicit lazy load, which raises
            # MissingGreenlet. The transients survive (they aren't mapped) and
            # `task_guid` is a plain UUID, so this snapshot is immune.
            suggestions.append(
                PendingSuggestion(
                    task_guid=task_guid,
                    suggestion=getattr(task, "_suggestion", None),
                    publish=getattr(task, "_datahub_publish", None),
                )
            )

        return suggestions, failed
