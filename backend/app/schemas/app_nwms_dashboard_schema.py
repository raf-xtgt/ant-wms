from datetime import datetime

from pydantic import BaseModel


class InventoryHealth(BaseModel):
    """SKU coverage and how much of it has run down.

    `low_stock_count` counts products whose total on-hand quantity is below their
    reorder point — including products with no inventory rows at all, which are
    the most under-stocked case there is.
    """

    total_skus: int
    low_stock_count: int


class OrderFunnel(BaseModel):
    """Order counts for the four operational statuses.

    'cancelled' is deliberately absent rather than folded into one of these: an
    order that was called off never moved through the funnel, and adding it to
    any bucket would overstate that stage's throughput.
    """

    pending: int
    picking: int
    packed: int
    shipped: int


class AgentSnapshot(BaseModel):
    """One agent's current standing, derived from Postgres alone.

    No DataHub read happens here on purpose — the dashboard loads on every
    login, and a metadata-index lag would make it show a stale or empty answer
    with no way for the viewer to tell. Same reasoning as the audit trail.

    `key` is the stable identifier the frontend keys its icon and link target
    off; `name` is display text and may be reworded without breaking anything.
    `last_active` is null for an agent that has never produced anything yet.
    """

    key: str
    name: str
    last_active: datetime | None
    headline: str


class DashboardSummaryResponse(BaseModel):
    inventory_health: InventoryHealth
    order_funnel: OrderFunnel
    agents: list[AgentSnapshot]
    inventory_value: float
