import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app_nwms_grn_import_job_model import GrnImportJob
from app.models.app_nwms_grn_item_model import GrnItem
from app.models.app_nwms_grn_model import Grn
from app.models.app_nwms_order_item_model import OrderItem
from app.models.app_nwms_order_model import Order
from app.models.app_nwms_product_model import Product
from app.models.app_nwms_putaway_task_model import PutawayTask
from app.models.app_nwms_shuffle_task_model import ShuffleTask
from app.models.app_nwms_wh_layout_node_location_model import WhLayoutNodeLocation
from app.schemas.app_nwms_audit_trail_schema import AuditTrailEvent, AuditTrailResponse

DATA_ENGINEER = "Data Engineer AI Agent"
PUTAWAY_PLANNER = "Putaway Planner AI Agent"
MARKET_TREND_ANALYST = "Market Trend Analyst AI Agent"
WAREHOUSE_OPTIMIZATION = "Warehouse Optimization AI Agent"

# One placeholder per pipeline stage the SKU hasn't reached yet — keeps every
# journey diagram the same six-stage shape regardless of how far along it is,
# which is the whole point: it should read as "here is the loop and where this
# SKU sits in it," not just a list of things that happened.
_PLACEHOLDERS: dict[str, str] = {
    "received": "No goods received via GRN yet",
    "putaway": "Not yet put away",
    "shipped": "Not yet shipped in any order",
    "classified": "Not yet analyzed by the Market Trend Analyst",
    "reslot": "No reslot activity",
}


class AuditTrailService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_journey(
        self, sku: str, tenant_guid: uuid.UUID
    ) -> AuditTrailResponse | None:
        product_result = await self.db.execute(
            select(Product).where(Product.tenant_guid == tenant_guid, Product.sku == sku)
        )
        product = product_result.scalar_one_or_none()
        if product is None:
            return None

        events: list[AuditTrailEvent] = []
        events.append(await self._onboarded_event(product))
        events.extend(await self._received_events(product, tenant_guid))
        events.extend(await self._putaway_events(product, tenant_guid))
        events.extend(await self._shipped_events(product, tenant_guid))
        events.extend(await self._classified_events(product))
        events.extend(await self._reslot_events(product, tenant_guid))

        return AuditTrailResponse(sku=product.sku, product_name=product.name, events=events)

    async def _onboarded_event(self, product: Product) -> AuditTrailEvent:
        # A putaway task sourced from 'inventory_upload' only exists if this
        # product's stock arrived through the CSV wizard, which is the Data
        # Engineer agent's path — a GRN-only product never gets one.
        result = await self.db.execute(
            select(PutawayTask.guid).where(
                PutawayTask.product_guid == product.guid,
                PutawayTask.source == "inventory_upload",
            ).limit(1)
        )
        via_csv = result.scalar_one_or_none() is not None

        if via_csv:
            return AuditTrailEvent(
                stage="onboarded",
                group="onboarded",
                label="Uploaded via inventory CSV",
                timestamp=product.created_date,
                agent=DATA_ENGINEER,
                datahub_note="Canonical inventory dataset, lineage, and quality notes published to DataHub.",
            )
        return AuditTrailEvent(
            stage="onboarded",
            group="onboarded",
            label="Product added",
            timestamp=product.created_date,
        )

    async def _received_events(
        self, product: Product, tenant_guid: uuid.UUID
    ) -> list[AuditTrailEvent]:
        result = await self.db.execute(
            select(GrnItem, Grn)
            .join(Grn, Grn.guid == GrnItem.grn_guid)
            .where(
                GrnItem.product_guid == product.guid,
                GrnItem.tenant_guid == tenant_guid,
                Grn.doc_status == "FINAL",
            )
            .order_by(GrnItem.created_date)
        )
        rows = result.all()
        if not rows:
            return [
                AuditTrailEvent(stage="received", group="received", label=_PLACEHOLDERS["received"])
            ]

        grn_guids = [grn.guid for _, grn in rows]
        import_result = await self.db.execute(
            select(GrnImportJob.grn_guid).where(GrnImportJob.grn_guid.in_(grn_guids))
        )
        bulk_uploaded_grns = {row[0] for row in import_result.all()}

        events: list[AuditTrailEvent] = []
        for item, grn in rows:
            via_csv = grn.guid in bulk_uploaded_grns
            events.append(
                AuditTrailEvent(
                    stage="received",
                    group="received",
                    label=f"Received via {grn.grn_number}",
                    detail=f"{item.quantity_received} units"
                    + (" — matched to a PO" if item.matched_po_item_guid else ""),
                    timestamp=item.created_date,
                    agent=DATA_ENGINEER if via_csv else None,
                    datahub_note=(
                        "GRN mapping and lineage published to DataHub." if via_csv else None
                    ),
                )
            )
        return events

    async def _putaway_events(
        self, product: Product, tenant_guid: uuid.UUID
    ) -> list[AuditTrailEvent]:
        result = await self.db.execute(
            select(PutawayTask, WhLayoutNodeLocation)
            .join(
                WhLayoutNodeLocation,
                WhLayoutNodeLocation.guid == PutawayTask.confirmed_location_guid,
            )
            .where(
                PutawayTask.product_guid == product.guid,
                PutawayTask.tenant_guid == tenant_guid,
                PutawayTask.status.in_(("stored", "completed")),
            )
            .order_by(PutawayTask.updated_date)
        )
        rows = result.all()
        if not rows:
            return [
                AuditTrailEvent(stage="putaway", group="putaway", label=_PLACEHOLDERS["putaway"])
            ]

        events: list[AuditTrailEvent] = []
        for task, location in rows:
            suggested = task.suggested_location_guid is not None
            events.append(
                AuditTrailEvent(
                    stage="putaway",
                    group="putaway",
                    label=f"Stored at {location.location_code}",
                    detail=f"{task.quantity} units",
                    timestamp=task.updated_date,
                    agent=PUTAWAY_PLANNER if suggested else None,
                    datahub_note=(
                        "Suggested location published to DataHub." if suggested else None
                    ),
                )
            )
        return events

    async def _shipped_events(
        self, product: Product, tenant_guid: uuid.UUID
    ) -> list[AuditTrailEvent]:
        result = await self.db.execute(
            select(OrderItem, Order)
            .join(Order, Order.guid == OrderItem.order_guid)
            .where(
                OrderItem.product_guid == product.guid,
                OrderItem.tenant_guid == tenant_guid,
                Order.status == "shipped",
            )
            .order_by(Order.order_date)
        )
        rows = result.all()
        if not rows:
            return [
                AuditTrailEvent(stage="shipped", group="shipped", label=_PLACEHOLDERS["shipped"])
            ]

        return [
            AuditTrailEvent(
                stage="shipped",
                group="shipped",
                label=f"Shipped in Order #{order.order_number}",
                detail=f"{item.quantity_picked} units",
                timestamp=order.order_date,
            )
            for item, order in rows
        ]

    async def _classified_events(self, product: Product) -> list[AuditTrailEvent]:
        if product.last_analysis_date is None:
            return [
                AuditTrailEvent(
                    stage="classified", group="classified", label=_PLACEHOLDERS["classified"]
                )
            ]

        return [
            AuditTrailEvent(
                stage="classified",
                group="classified",
                label=f"Classified as {product.demand_classification}",
                detail=product.demand_rationale,
                timestamp=product.last_analysis_date,
                agent=MARKET_TREND_ANALYST,
                datahub_note="Demand tag and rationale document written to this SKU's DataHub entity.",
            )
        ]

    async def _reslot_events(
        self, product: Product, tenant_guid: uuid.UUID
    ) -> list[AuditTrailEvent]:
        result = await self.db.execute(
            select(ShuffleTask)
            .where(ShuffleTask.product_guid == product.guid, ShuffleTask.tenant_guid == tenant_guid)
            .order_by(ShuffleTask.created_date)
        )
        tasks = list(result.scalars())
        if not tasks:
            return [
                AuditTrailEvent(stage="reslot", group="reslot", label=_PLACEHOLDERS["reslot"])
            ]

        events: list[AuditTrailEvent] = []
        for task in tasks:
            events.append(
                AuditTrailEvent(
                    stage="reslot",
                    group="reslot_flagged",
                    label="Flagged for reslot",
                    detail=task.reason,
                    timestamp=task.created_date,
                    agent=WAREHOUSE_OPTIMIZATION,
                    datahub_note="reslot-candidate tag applied to this SKU's DataHub entity.",
                )
            )
            if task.status == "completed":
                events.append(
                    AuditTrailEvent(
                        stage="reslot",
                        group="reslot_resolved",
                        label="Reslot resolved",
                        detail=f"{task.quantity} units relocated",
                        timestamp=task.updated_date,
                        datahub_note="reslot-candidate tag replaced with reslot-resolved in DataHub.",
                    )
                )
        return events
