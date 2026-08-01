"""LLM narration for a reslot decision — mirrors putaway_planner/suggest_location.py's
_generate_rationale() pattern exactly.

The LLM has no tools. It receives the pre-computed decision and writes 1–3 sentences.
Falls back to a deterministic string if the LLM fails.
"""

from __future__ import annotations

import logging
import uuid

from app.agents.warehouse_optimization.agent import AGENT_NAME, build_optimization_agent

logger = logging.getLogger(__name__)

MAX_AGENT_STEPS = 6


def _build_narration_prompt(
    *,
    product_sku: str,
    demand_tag: str | None,
    from_location_code: str,
    to_location_code: str,
    from_pick_path_cost: float,
    to_pick_path_cost: float,
    quantity: int,
    priority: str,
    consolidation: bool,
    aging_days: int | None,
) -> str:
    """Build the prompt for the LLM narration step."""
    parts = [
        f"Product SKU: {product_sku}",
        f"Demand classification: {demand_tag or 'none'}",
        f"Current location: {from_location_code} (pick-path-cost: {from_pick_path_cost:.1f})",
        f"Recommended location: {to_location_code} (pick-path-cost: {to_pick_path_cost:.1f})",
        f"Quantity to move: {quantity} units",
        f"Priority: {priority}",
        f"Consolidation with existing stock at destination: {'yes' if consolidation else 'no'}",
    ]
    if aging_days is not None:
        parts.append(f"Days since last movement: {aging_days}")

    cost_delta = from_pick_path_cost - to_pick_path_cost
    if demand_tag == "trending-up":
        parts.append(f"Strategy: move closer to dispatch (cost reduction: {cost_delta:.1f} units) for rising demand.")
    elif demand_tag == "declining-demand":
        parts.append(f"Strategy: move to back zone (cost increase: {abs(cost_delta):.1f} units) to free prime space for faster movers.")
    else:
        parts.append("Strategy: rebalance based on current scoring.")

    parts.append("\nWrite 1–3 sentences explaining why this relocation is recommended.")
    return "\n".join(parts)


def _fallback_rationale(
    *,
    product_sku: str,
    demand_tag: str | None,
    from_location_code: str,
    to_location_code: str,
    from_pick_path_cost: float,
    to_pick_path_cost: float,
    consolidation: bool,
) -> str:
    """Deterministic rationale when the LLM is unavailable."""
    parts = []
    if demand_tag == "trending-up":
        parts.append(
            f"{product_sku} has rising demand — moving from {from_location_code} "
            f"(cost {from_pick_path_cost:.1f}) to {to_location_code} "
            f"(cost {to_pick_path_cost:.1f}) reduces pick distance."
        )
    elif demand_tag == "declining-demand":
        parts.append(
            f"{product_sku} has declining demand — moving from {from_location_code} "
            f"(cost {from_pick_path_cost:.1f}) to {to_location_code} "
            f"(cost {to_pick_path_cost:.1f}) frees prime space for faster movers."
        )
    else:
        parts.append(
            f"Relocating {product_sku} from {from_location_code} to {to_location_code} "
            f"improves scoring alignment."
        )
    if consolidation:
        parts.append("Also consolidates with existing stock at the destination.")
    return " ".join(parts)


async def generate_rationale(
    *,
    product_sku: str,
    demand_tag: str | None,
    from_location_code: str,
    to_location_code: str,
    from_pick_path_cost: float,
    to_pick_path_cost: float,
    quantity: int,
    priority: str,
    consolidation: bool,
    aging_days: int | None = None,
) -> str:
    """Ask the LLM for a plain-prose rationale. Falls back to deterministic."""
    try:
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService
        from google.genai import types

        agent = build_optimization_agent()
        session_service = InMemorySessionService()
        session_id = f"optimization-{uuid.uuid4()}"
        await session_service.create_session(
            app_name=AGENT_NAME, user_id="system", session_id=session_id
        )

        runner = Runner(app_name=AGENT_NAME, agent=agent, session_service=session_service)
        message = types.Content(
            role="user",
            parts=[types.Part(text=_build_narration_prompt(
                product_sku=product_sku,
                demand_tag=demand_tag,
                from_location_code=from_location_code,
                to_location_code=to_location_code,
                from_pick_path_cost=from_pick_path_cost,
                to_pick_path_cost=to_pick_path_cost,
                quantity=quantity,
                priority=priority,
                consolidation=consolidation,
                aging_days=aging_days,
            ))],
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
            return final_text.strip()
    except Exception as exc:
        logger.warning("LLM rationale generation failed, using deterministic fallback: %s", exc)

    return _fallback_rationale(
        product_sku=product_sku,
        demand_tag=demand_tag,
        from_location_code=from_location_code,
        to_location_code=to_location_code,
        from_pick_path_cost=from_pick_path_cost,
        to_pick_path_cost=to_pick_path_cost,
        consolidation=consolidation,
    )
