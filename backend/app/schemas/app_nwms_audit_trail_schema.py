from datetime import datetime
from pydantic import BaseModel


class AuditTrailEvent(BaseModel):
    """One box in the SKU journey diagram.

    `timestamp` and `agent` are both nullable on purpose: a null timestamp is a
    "not yet reached" placeholder for a pipeline stage, and a null agent means
    the step was human/system-driven rather than one of the four AI agents.

    `group` is finer-grained than `stage` — it is the key the frontend rolls
    repeats up under. Two events only collapse into one "×N" card if they
    share a `group`, not just a `stage`: "reslot" has two distinct groups
    (flagged / resolved) so a SKU with several reslot cycles doesn't get its
    flag and resolve events merged into one meaningless pile.
    """

    stage: str
    group: str
    label: str
    detail: str | None = None
    timestamp: datetime | None = None
    agent: str | None = None
    datahub_note: str | None = None


class AuditTrailResponse(BaseModel):
    sku: str
    product_name: str
    events: list[AuditTrailEvent]
