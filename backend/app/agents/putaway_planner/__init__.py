"""Agent 2 — the Putaway Planner Agent (agent_specifications.md §4).

`suggest_location()` is the only thing the service layer imports from here.
"""

from app.agents.putaway_planner.suggest_location import (
    LocationSuggestion,
    suggest_location,
)

__all__ = [
    "LocationSuggestion",
    "suggest_location",
]
