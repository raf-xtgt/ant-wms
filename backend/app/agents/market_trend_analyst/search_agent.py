"""LLM call #1 — category market-signal blurbs via google_search.

One ADK Agent with tools=[google_search] and NOTHING else (per ADK limitations:
google_search cannot be combined with other tools in one agent call).

One call per cycle covering ALL distinct eligible categories at once (not one
call per category — bound the cost). Asks for a short (1-2 sentence) current
market-trend blurb per category.

Output format: plain text, one category per line using "CATEGORY: blurb" delimiter.
Not JSON — built-in grounding tools and strict structured output don't mix reliably.
"""

from __future__ import annotations

import logging
import uuid

from google.adk.agents import Agent

logger = logging.getLogger(__name__)

AGENT_NAME = "ant_wms_trend_search_agent"
MODEL = "gemini-2.5-flash"
MAX_AGENT_STEPS = 10

INSTRUCTION = """\
You are a market research assistant. You will be given a list of product categories.
For each category, search for current market trends and provide a short (1-2 sentence)
blurb about whether demand for that category is generally rising, falling, or stable
in the US market right now.

Format your response as plain text with one category per line, using this exact format:
CATEGORY_NAME: Your 1-2 sentence blurb about the trend.

Example:
Electronics: Consumer electronics demand is rising driven by back-to-school season and new product launches.
Pet Food: Pet food sales remain stable with slight growth in premium segments.

If you cannot find useful information about a category, simply omit it from your response.
Do not make up trends — only report what you can verify from search results.
"""


def build_search_agent() -> Agent:
    """Build the search agent. google_search is the ONLY tool."""
    from google.adk.tools import google_search

    return Agent(
        model=MODEL,
        name=AGENT_NAME,
        description="Searches the web for current market trends per product category.",
        instruction=INSTRUCTION,
        tools=[google_search],
    )


def _build_search_prompt(categories: list[str]) -> str:
    """Build the user message listing categories to research."""
    cat_list = "\n".join(f"- {cat}" for cat in categories)
    return (
        f"Research current US market demand trends for the following product categories:\n\n"
        f"{cat_list}\n\n"
        f"For each category, provide a 1-2 sentence blurb about whether demand is "
        f"rising, falling, or stable. Use the format: CATEGORY_NAME: blurb"
    )


def _parse_blurbs(text: str, categories: list[str]) -> dict[str, str]:
    """Parse the LLM's plain-text output into {category: blurb}.

    Tolerant: if a category doesn't appear, it's just missing from the dict.
    Case-insensitive matching on category names.
    """
    # Build a case-insensitive lookup
    cat_lower = {c.lower().strip(): c for c in categories}
    result: dict[str, str] = {}

    for line in text.strip().splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        # Split on the first colon
        name_part, _, blurb_part = line.partition(":")
        name_clean = name_part.strip().lower()
        blurb_clean = blurb_part.strip()
        if not blurb_clean:
            continue
        # Match against known categories
        if name_clean in cat_lower:
            result[cat_lower[name_clean]] = blurb_clean

    return result


async def fetch_category_blurbs(categories: list[str]) -> dict[str, str]:
    """Run the search agent to get market-trend blurbs for each category.

    Returns {category: blurb}. Categories with no usable blurb are simply absent.
    Falls back to an empty dict if the LLM fails entirely.
    """
    if not categories:
        return {}

    try:
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService
        from google.genai import types

        agent = build_search_agent()
        session_service = InMemorySessionService()
        session_id = f"trend-search-{uuid.uuid4()}"
        await session_service.create_session(
            app_name=AGENT_NAME, user_id="system", session_id=session_id
        )

        runner = Runner(
            app_name=AGENT_NAME, agent=agent, session_service=session_service
        )
        message = types.Content(
            role="user",
            parts=[types.Part(text=_build_search_prompt(categories))],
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
            return _parse_blurbs(final_text, categories)

    except Exception as exc:
        logger.warning("Search agent failed, returning no blurbs: %s", exc)

    return {}
