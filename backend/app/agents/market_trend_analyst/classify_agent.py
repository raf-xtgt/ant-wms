"""LLM call #2 — demand classification via a no-tools agent with output_schema.

One ADK Agent with tools=[] — no tools at all, not even DataHub tools. Everything
it reasons over (velocity numbers, category blurbs) is already assembled into the
prompt by the deterministic step.

Because there are no tools, ADK's output_schema is safe and preferable to the
Data Engineer Agent's fenced-JSON workaround. One call per cycle covering every
eligible SKU at once.
"""

from __future__ import annotations

import logging
import uuid
from typing import Literal

from pydantic import BaseModel, Field

from google.adk.agents import Agent

logger = logging.getLogger(__name__)

AGENT_NAME = "ant_wms_trend_classify_agent"
MODEL = "gemini-2.5-flash"
MAX_AGENT_STEPS = 6


# ---------------------------------------------------------------------------
# Output schema (Pydantic model for ADK's output_schema)
# ---------------------------------------------------------------------------


class SkuClassification(BaseModel):
    """Classification result for one SKU."""

    sku: str = Field(description="The product SKU code")
    classification: Literal["trending-up", "declining-demand", "stable-demand"] = Field(
        description="The demand classification"
    )
    rationale: str = Field(
        description="1-3 sentence rationale explaining the classification, "
        "mentioning both the velocity delta and the category signal when available"
    )


class ClassificationOutput(BaseModel):
    """The full classification output for all SKUs in a cycle."""

    classifications: list[SkuClassification] = Field(
        description="One classification per eligible SKU"
    )


# ---------------------------------------------------------------------------
# Agent definition
# ---------------------------------------------------------------------------

INSTRUCTION = """\
You are the Ant WMS **Market Trend Analyst Agent**.

You will be given a list of products with their sales velocity data (units picked
in the current 30-day window vs the prior 30-day window) and, where available,
a short external market-trend blurb for their product category.

Your job is to classify each product's demand trajectory as one of:
- **trending-up**: demand is rising (either the velocity delta is clearly positive,
  or the category signal indicates growth, or both)
- **declining-demand**: demand is falling (velocity clearly down, or category
  signal indicates contraction, or both)
- **stable-demand**: no significant change in either direction

Guidelines:
- The velocity delta is the PRIMARY signal. A large percentage change (>20%)
  strongly suggests trending-up or declining-demand.
- The category blurb is a SECONDARY signal. It can reinforce or contradict the
  velocity data.
- When they disagree (e.g. rising internal velocity but a negative category
  signal), classify based on the stronger signal and explicitly note the
  disagreement in your rationale.
- A product with very low volume in both windows (< 5 units total) should
  generally be classified as stable-demand unless the category signal is very
  strong.
- Keep rationales to 1-3 sentences. Be specific about the numbers.
"""


def build_classify_agent() -> Agent:
    """Build the classification agent. No tools — output_schema only."""
    return Agent(
        model=MODEL,
        name=AGENT_NAME,
        description="Classifies product demand trajectories based on velocity data and market signals.",
        instruction=INSTRUCTION,
        tools=[],  # Deliberately empty — structured output only.
        output_schema=ClassificationOutput,
    )


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------


def _build_classify_prompt(
    velocities: list[dict],
    category_blurbs: dict[str, str],
) -> str:
    """Build the user message with velocity data and category blurbs.

    Each velocity dict has: sku, product_name, category, current_velocity, prior_velocity.
    """
    lines = ["Classify the demand trajectory for each of the following products:\n"]

    for v in velocities:
        sku = v["sku"]
        name = v["product_name"]
        current = v["current_velocity"]
        prior = v["prior_velocity"]
        category = v.get("category") or "uncategorized"

        delta = current - prior
        if prior > 0:
            pct = f"{(delta / prior * 100):+.0f}%"
        elif current > 0:
            pct = "+∞%"
        else:
            pct = "0%"

        line = (
            f"- **{sku}** ({name}): current={current}, prior={prior}, "
            f"delta={delta:+d} ({pct}), category={category}"
        )
        lines.append(line)

    # Add category blurbs section if any exist
    if category_blurbs:
        lines.append("\n## External market signals by category:\n")
        for cat, blurb in category_blurbs.items():
            lines.append(f"- **{cat}**: {blurb}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


async def classify_skus(
    velocities: list[dict],
    category_blurbs: dict[str, str],
) -> list[SkuClassification]:
    """Run the classification agent on all eligible SKUs.

    Returns a list of SkuClassification. Falls back to empty list if LLM fails.
    """
    if not velocities:
        return []

    try:
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService
        from google.genai import types

        agent = build_classify_agent()
        session_service = InMemorySessionService()
        session_id = f"trend-classify-{uuid.uuid4()}"
        await session_service.create_session(
            app_name=AGENT_NAME, user_id="system", session_id=session_id
        )

        runner = Runner(
            app_name=AGENT_NAME, agent=agent, session_service=session_service
        )
        message = types.Content(
            role="user",
            parts=[types.Part(text=_build_classify_prompt(velocities, category_blurbs))],
        )

        final_text = ""
        steps = 0
        async for event in runner.run_async(
            user_id="system", session_id=session_id, new_message=message
        ):
            steps += 1
            if steps > MAX_AGENT_STEPS:
                break
            if event.is_final_response() and event.content and event.content.parts:
                final_text = "".join(part.text or "" for part in event.content.parts)

        if final_text.strip():
            # output_schema means the response is JSON — parse it
            import json
            from json_repair import repair_json

            repaired = repair_json(final_text, return_objects=False)
            data = json.loads(repaired)

            # The output_schema wraps in ClassificationOutput
            if isinstance(data, dict) and "classifications" in data:
                output = ClassificationOutput.model_validate(data)
                return output.classifications
            elif isinstance(data, list):
                # Sometimes the model returns just the list
                return [SkuClassification.model_validate(item) for item in data]

    except Exception as exc:
        logger.warning("Classification agent failed: %s", exc)

    return []
