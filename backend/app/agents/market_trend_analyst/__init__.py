"""Agent 3 — the Market Trend Analyst Agent (agent_specifications.md §5).

`run_cycle()` is the only thing the router imports from here.
"""

from app.agents.market_trend_analyst.run_cycle import (
    CycleResult,
    run_cycle,
)

__all__ = [
    "CycleResult",
    "run_cycle",
]
