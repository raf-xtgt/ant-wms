"""The Warehouse Optimization Agent's ADK definition (agent_specifications.md §6).

Same shape as Putaway Planner (agent.py): tools=[], narration only. The LLM
receives a pre-computed reslot decision and writes 1–3 sentences explaining
why the move was recommended. The scoring, staleness checks, and DataHub I/O
are all deterministic Python elsewhere.
"""

from __future__ import annotations

import logging

from google.adk.agents import Agent

logger = logging.getLogger(__name__)

AGENT_NAME = "ant_wms_warehouse_optimization_agent"
MODEL = "gemini-2.5-flash"

DESCRIPTION = (
    "Narrates why a specific relocation (shuffle task) was recommended, "
    "given the pre-computed scoring decision."
)

INSTRUCTION = """\
You are the Ant WMS **Warehouse Optimization Agent**.

A deterministic algorithm has already identified that a product is mis-slotted
(its current storage location doesn't match where the scoring algorithm would
place it today given its current demand classification). Your job is to write a
short, clear rationale (1–3 sentences) explaining the recommendation to a
warehouse manager who will see it in the "Reslot Recommendations" panel.

You will be given:
- The product SKU and its current demand classification tag.
- The current location code and its pick-path-cost (distance to dispatch).
- The recommended new location code and its pick-path-cost.
- The quantity of units to move.
- The priority level assigned and why.
- Whether consolidation with existing stock at the destination applies.

Write your rationale in plain prose. Do NOT use JSON, markdown, bullet points, or
any structured format. Just 1–3 natural sentences that a warehouse manager can
read at a glance. Mention the key factors: demand classification, the cost
improvement, and any consolidation or aging considerations.
"""


def build_optimization_agent() -> Agent:
    """Build the agent. No tools — it only narrates."""
    return Agent(
        model=MODEL,
        name=AGENT_NAME,
        description=DESCRIPTION,
        instruction=INSTRUCTION,
        tools=[],  # Deliberately empty — narration only.
    )
