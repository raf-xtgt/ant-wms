"""The Putaway Planner Agent's ADK definition (agent_specifications.md §4).

This agent is **much thinner** than the Data Engineer Agent. Its LLM has no tools
at all — no DataHub tools, no database tools, nothing. It receives a pre-computed
decision (the winning location, its distance, the consolidation signal, the demand
tag) and writes 1–3 sentences of plain prose explaining why this location was
chosen. That narration is the entire LLM surface area.

The scoring, candidate evaluation, DataHub tag-read, and persistence are all
deterministic Python in suggest_location.py and the service layer. The LLM is
called only to produce a human-readable rationale string.
"""

from __future__ import annotations

import logging

from google.adk.agents import Agent

logger = logging.getLogger(__name__)

AGENT_NAME = "ant_wms_putaway_planner_agent"
MODEL = "gemini-2.5-flash"

DESCRIPTION = (
    "Narrates why a specific storage location was chosen for a putaway task, "
    "given the pre-computed scoring inputs."
)

INSTRUCTION = """\
You are the Ant WMS **Putaway Planner Agent**.

A deterministic algorithm has already chosen the best storage location for a batch
of newly-received stock. Your job is to write a short, clear rationale (1–3
sentences) explaining the choice to a warehouse operator who will see it in the
"Suggested Location" panel.

You will be given:
- The winning location's code and its pick-path-cost (distance to the nearest
  shipping/packing zone — lower = faster to pick from).
- Whether the product already has inventory at this location (consolidation).
- The product's current demand classification tag, if any (trending-up,
  declining-demand, stable-demand, or none).
- The runner-up location's pick-path-cost, for comparison.

Write your rationale in plain prose. Do NOT use JSON, markdown, bullet points, or
any structured format. Just 1–3 natural sentences that a warehouse worker can
read at a glance. Mention the key factor(s) that drove the choice — e.g. "close
to shipping," "consolidates with existing stock," "back zone suits declining
demand."
"""


def build_putaway_planner_agent() -> Agent:
    """Build the agent. No tools — it only narrates."""
    return Agent(
        model=MODEL,
        name=AGENT_NAME,
        description=DESCRIPTION,
        instruction=INSTRUCTION,
        tools=[],  # Deliberately empty — narration only.
    )
