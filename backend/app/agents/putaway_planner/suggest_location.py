"""The one entry point the service layer has into the Putaway Planner Agent.

`suggest_location()` does the deterministic scoring (pick-path-cost, demand bias,
consolidation), then asks the LLM for a short prose rationale. The caller gets back
a validated `LocationSuggestion`; nothing else in the app imports `google.adk`.

Unlike Agent 1 (which needed complex JSON parsing and tool-call streaming), this
agent's LLM interaction is a single plain-text reply with no tools and no
structured output to parse.
"""

from __future__ import annotations

import logging
import math
import uuid
from dataclasses import dataclass, field
from typing import Any

from app.agents.putaway_planner.agent import AGENT_NAME, build_putaway_planner_agent

logger = logging.getLogger(__name__)

# Guard against a runaway response loop (shouldn't happen with no tools, but safe).
MAX_AGENT_STEPS = 6

# Demand bias multipliers applied to the raw pick-path-cost.
# trending-up → prefer lower cost (fast-pick) → multiply cost by >1 to penalise
# far locations more heavily.
# declining-demand → invert the preference (prefer higher cost / back zones)
# by using a negative multiplier that flips the ranking direction.
# stable-demand / no tag → no bias, score on raw distance only.
DEMAND_BIAS: dict[str | None, float] = {
    "trending-up": 1.5,
    "declining-demand": -0.8,
    "stable-demand": 1.0,
    None: 1.0,
}

# Bonus subtracted from the effective score for a location that already holds the
# same product. Units are the same as Euclidean grid distance.
CONSOLIDATION_BONUS = 3.0


@dataclass(frozen=True)
class CandidateLocation:
    """A scored candidate for the putaway task."""

    location_guid: uuid.UUID
    location_code: str
    node_x: int
    node_y: int
    raw_distance: float  # Euclidean distance to nearest shipping/packing node
    has_same_product: bool
    effective_score: float  # Lower is better


@dataclass
class LocationSuggestion:
    """The agent's output — everything the service needs to persist."""

    location_guid: uuid.UUID
    location_code: str
    confidence: float  # 0.0–1.0
    rationale: str
    pick_path_cost: float
    runner_up_cost: float | None = None
    demand_tag: str | None = None
    consolidation: bool = False
    candidates_evaluated: int = 0


@dataclass(frozen=True)
class ScoringInputs:
    """Everything the deterministic scorer needs, pre-loaded by the service."""

    # Each candidate: (location_guid, location_code, parent_node_x, parent_node_y)
    candidates: list[tuple[uuid.UUID, str, int, int]]
    # (x, y) of every shipping/packing-station node in the same warehouse
    dispatch_points: list[tuple[int, int]]
    # Set of location_guids that already hold this product
    locations_with_same_product: set[uuid.UUID]
    # The demand tag read from DataHub (or None if the SKU entity doesn't exist)
    demand_tag: str | None = None


def _euclidean(x1: int, y1: int, x2: int, y2: int) -> float:
    """Euclidean distance on the grid. This is the Pick Path Cost metric.

    Chosen over Manhattan distance because racks can be walked around diagonally
    in most micro-warehouse layouts. The choice is consistent everywhere this
    codebase computes pick-path-cost.
    """
    return math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)


def _min_distance_to_dispatch(
    node_x: int, node_y: int, dispatch_points: list[tuple[int, int]]
) -> float:
    """Distance from a candidate's parent node to the nearest dispatch point."""
    if not dispatch_points:
        # No shipping/packing zone on this floor — all candidates are equidistant
        # (effectively infinite, but we use a large constant so scoring still works).
        return 999.0
    return min(_euclidean(node_x, node_y, dx, dy) for dx, dy in dispatch_points)


def score_candidates(inputs: ScoringInputs) -> list[CandidateLocation]:
    """Score and rank all candidate locations. Lower effective_score = better.

    The scoring formula:
      effective_score = raw_distance * demand_bias - consolidation_bonus

    Where:
    - raw_distance: Euclidean distance from the location's parent node to the
      nearest shipping/packing-station node.
    - demand_bias: multiplier based on the product's demand tag.
      * trending-up (1.5): amplifies distance penalty → closer locations win
        more decisively.
      * declining-demand (-0.8): INVERTS the distance preference — farther
        locations get a negative (lower) score, making them win. The magnitude
        < 1.0 ensures it's a preference not a hard rule; consolidation can
        still override.
      * stable-demand / no tag (1.0): no bias, pure distance ranking.
    - consolidation_bonus: flat bonus subtracted for locations already holding
      the same product (encourages co-location).

    Known gap (agent_specifications.md §4 step 3): no column stores a location's
    capacity, so this cannot check whether a candidate actually has room. This is
    the same gap present in the manual "Assign Location" flow.
    """
    bias = DEMAND_BIAS.get(inputs.demand_tag, 1.0)
    scored: list[CandidateLocation] = []

    for loc_guid, loc_code, node_x, node_y in inputs.candidates:
        raw_dist = _min_distance_to_dispatch(node_x, node_y, inputs.dispatch_points)
        has_product = loc_guid in inputs.locations_with_same_product
        bonus = CONSOLIDATION_BONUS if has_product else 0.0
        effective = raw_dist * bias - bonus
        scored.append(
            CandidateLocation(
                location_guid=loc_guid,
                location_code=loc_code,
                node_x=node_x,
                node_y=node_y,
                raw_distance=raw_dist,
                has_same_product=has_product,
                effective_score=effective,
            )
        )

    scored.sort(key=lambda c: c.effective_score)
    return scored


def compute_confidence(
    winner: CandidateLocation,
    runner_up: CandidateLocation | None,
    demand_tag: str | None,
    has_consolidation: bool,
) -> float:
    """Confidence reflects how decisively the winner beat the runner-up and how
    much signal fed the scoring.

    - Base confidence from the margin between winner and runner-up (larger margin
      → more decisive → higher confidence).
    - Boosted by the presence of a demand tag (+0.1) and consolidation (+0.1).
    - A brand-new product with no tag, no existing inventory, and many similarly-
      scored candidates yields a low confidence; a product with both signals and
      a clear winner yields a high one.
    """
    if runner_up is None:
        # Only one candidate — we're maximally confident in a trivial choice
        # but have minimal signal.
        margin_confidence = 0.7
    else:
        gap = runner_up.effective_score - winner.effective_score
        # Normalise the gap to a 0–1 scale. A gap of 5+ grid units is "very decisive."
        margin_confidence = min(0.7, gap / 5.0 * 0.7)

    signal_bonus = 0.0
    if demand_tag is not None:
        signal_bonus += 0.1
    if has_consolidation:
        signal_bonus += 0.1

    return min(1.0, max(0.05, margin_confidence + signal_bonus + 0.1))


def _build_narration_prompt(
    *,
    winner: CandidateLocation,
    runner_up: CandidateLocation | None,
    demand_tag: str | None,
    product_sku: str,
) -> str:
    """Build the prompt for the LLM narration step."""
    parts = [
        f"Product SKU: {product_sku}",
        f"Winning location: {winner.location_code} (pick-path-cost: {winner.raw_distance:.1f})",
    ]
    if runner_up:
        parts.append(f"Runner-up location: {runner_up.location_code} (pick-path-cost: {runner_up.raw_distance:.1f})")
    parts.append(f"Consolidation with existing stock: {'yes' if winner.has_same_product else 'no'}")
    parts.append(f"Demand classification: {demand_tag or 'none (product not yet classified)'}")

    if demand_tag == "trending-up":
        parts.append("Strategy: prefer fast-pick zones (low pick-path-cost) for rising demand.")
    elif demand_tag == "declining-demand":
        parts.append("Strategy: prefer back zones (higher pick-path-cost) for falling demand.")
    else:
        parts.append("Strategy: balanced placement on pick-path-cost and consolidation.")

    parts.append("\nWrite 1–3 sentences explaining why this location was chosen.")
    return "\n".join(parts)


async def _generate_rationale(
    *,
    winner: CandidateLocation,
    runner_up: CandidateLocation | None,
    demand_tag: str | None,
    product_sku: str,
) -> str:
    """Ask the LLM for a plain-prose rationale. Falls back to a deterministic
    string if the LLM fails or is unavailable."""
    try:
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService
        from google.genai import types

        agent = build_putaway_planner_agent()
        session_service = InMemorySessionService()
        session_id = f"putaway-{uuid.uuid4()}"
        await session_service.create_session(
            app_name=AGENT_NAME, user_id="system", session_id=session_id
        )

        runner = Runner(app_name=AGENT_NAME, agent=agent, session_service=session_service)
        message = types.Content(
            role="user",
            parts=[types.Part(text=_build_narration_prompt(
                winner=winner,
                runner_up=runner_up,
                demand_tag=demand_tag,
                product_sku=product_sku,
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

    # Deterministic fallback — always produces a usable rationale.
    return _fallback_rationale(winner=winner, demand_tag=demand_tag)


def _fallback_rationale(
    *, winner: CandidateLocation, demand_tag: str | None
) -> str:
    """Deterministic rationale when the LLM is unavailable."""
    parts = []
    if winner.has_same_product:
        parts.append(f"Consolidates with existing stock at {winner.location_code}.")
    if demand_tag == "trending-up":
        parts.append(f"Fast-pick zone (distance {winner.raw_distance:.1f}) suits rising demand.")
    elif demand_tag == "declining-demand":
        parts.append(f"Back zone (distance {winner.raw_distance:.1f}) suits declining demand.")
    else:
        parts.append(f"Closest to dispatch (distance {winner.raw_distance:.1f}).")
    return " ".join(parts)


async def suggest_location(
    *,
    inputs: ScoringInputs,
    product_sku: str,
) -> LocationSuggestion | None:
    """Run the Putaway Planner Agent: score candidates, pick a winner, narrate.

    Returns None if there are no candidate locations (warehouse has no active bins).
    """
    if not inputs.candidates:
        return None

    ranked = score_candidates(inputs)
    winner = ranked[0]
    runner_up = ranked[1] if len(ranked) > 1 else None

    confidence = compute_confidence(
        winner=winner,
        runner_up=runner_up,
        demand_tag=inputs.demand_tag,
        has_consolidation=winner.has_same_product,
    )

    rationale = await _generate_rationale(
        winner=winner,
        runner_up=runner_up,
        demand_tag=inputs.demand_tag,
        product_sku=product_sku,
    )

    return LocationSuggestion(
        location_guid=winner.location_guid,
        location_code=winner.location_code,
        confidence=confidence,
        rationale=rationale,
        pick_path_cost=winner.raw_distance,
        runner_up_cost=runner_up.raw_distance if runner_up else None,
        demand_tag=inputs.demand_tag,
        consolidation=winner.has_same_product,
        candidates_evaluated=len(ranked),
    )
