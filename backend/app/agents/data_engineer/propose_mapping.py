"""The one entry point the service layer has into the Data Engineer Agent.

Everything ADK — Runner, session service, event stream, prompt assembly, response
parsing — is hidden behind `propose_mapping()`. Callers hand over a column preview
and get back a validated `MappingProposal`; nothing else in the app imports
`google.adk`.

Why the response is parsed by hand rather than with ADK's `output_schema`:
adk-docs/docs/agents/llm-agents.md warns that `output_schema` together with
`tools` is only reliably supported on Gemini 3.0. This agent runs on
gemini-2.5-flash and its whole value comes from its DataHub tools, so the
documented workaround applies — instruct the model to emit one fenced JSON block
and parse that ourselves. `json_repair` absorbs the usual LLM JSON sins (trailing
commas, unescaped quotes, a stray line of prose inside the fence).
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import TYPE_CHECKING, Any

from json_repair import repair_json
from pydantic import BaseModel, Field

from app.agents.data_engineer.agent import AGENT_NAME, MODEL, build_data_engineer_agent
from app.agents.datahub_client import build_client
from app.schemas.app_nwms_data_import_job_schema import CANONICAL_FIELDS

if TYPE_CHECKING:  # pragma: no cover - typing only
    from datahub.sdk.main_client import DataHubClient

logger = logging.getLogger(__name__)

# How many sample values per column go into the prompt. Enough for the model to
# tell a SKU from a bin code, few enough to keep the prompt small and to avoid
# shipping a customer's whole spreadsheet to the model.
SAMPLE_VALUES_PER_COLUMN = 5

# Guard against a runaway tool loop inside a request-scoped endpoint.
MAX_AGENT_STEPS = 24

_FENCED_JSON = re.compile(r"```(?:json)?\s*(.+?)\s*```", re.DOTALL)


class ProposalParseError(Exception):
    """The agent replied, but its reply contained no usable JSON proposal."""


# ---------------------------------------------------------------------------
# The validated shape of a proposal
# ---------------------------------------------------------------------------


class ColumnMapping(BaseModel):
    raw_column: str
    canonical_field: str
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str = ""


class UnmatchedColumn(BaseModel):
    raw_column: str
    reason: str = ""


class ToolCall(BaseModel):
    """One read-only DataHub tool call the agent made, and what came back.

    Kept on the proposal rather than only in the logs because it is the evidence
    for agent_specifications.md §2's definition of done: that a later import is
    *visibly* informed by an earlier one. Without the trace, "the search found the
    prior upload" is an unfalsifiable claim.
    """

    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    result_preview: str = ""


class MappingProposal(BaseModel):
    """What the agent proposes. Nothing here is persisted until a human confirms."""

    mappings: list[ColumnMapping] = Field(default_factory=list)
    unmatched_columns: list[UnmatchedColumn] = Field(default_factory=list)
    prior_mapping_note: str | None = None
    prior_raw_upload_urns: list[str] = Field(default_factory=list)
    overall_confidence: float | None = None
    narrative: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)

    def as_mapping_json(self) -> dict[str, str | None]:
        """The proposal in the `{raw column: canonical field}` shape /validate takes.

        Unmatched columns are included as explicit nulls so the wizard renders a
        row for every column in the file rather than silently dropping the ones
        the agent could not place.
        """
        mapping: dict[str, str | None] = {
            item.raw_column: item.canonical_field for item in self.mappings
        }
        for item in self.unmatched_columns:
            mapping.setdefault(item.raw_column, None)
        return mapping


# ---------------------------------------------------------------------------
# Prompt
# ---------------------------------------------------------------------------


def _column_preview(headers: list[str], sample_rows: list[list[str]]) -> str:
    lines = []
    for index, header in enumerate(headers):
        samples = []
        for row in sample_rows:
            value = row[index] if index < len(row) else ""
            if value.strip():
                samples.append(value.strip())
            if len(samples) >= SAMPLE_VALUES_PER_COLUMN:
                break
        rendered = ", ".join(repr(value) for value in samples) or "(all blank)"
        lines.append(f"{index + 1}. {header!r} — sample values: {rendered}")
    return "\n".join(lines)


def build_prompt(
    *,
    tenant_guid: uuid.UUID | str,
    job_guid: uuid.UUID | str,
    filename: str,
    headers: list[str],
    sample_rows: list[list[str]],
) -> str:
    return f"""\
A new inventory file has been uploaded and is waiting on a column mapping.

Tenant:   {tenant_guid}
Job:      {job_guid}
Filename: {filename}

Columns detected in the file, with sample values from the first rows:

{_column_preview(headers, sample_rows)}

Propose the mapping. Ground it in the canonical schema and glossary in DataHub,
and check whether this tenant has uploaded something equivalent before — if it
has, reuse the mapping a human already confirmed rather than guessing again.
"""


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _extract_json_block(text: str) -> dict[str, Any]:
    """Pull the proposal object out of the model's reply.

    Tries each fenced block last-first (the contract puts the proposal at the end,
    and an earlier fence is more likely to be an illustrative snippet), then falls
    back to repairing the whole reply for the case where the model dropped the
    fence entirely.
    """
    candidates = [match.strip() for match in _FENCED_JSON.findall(text)]
    candidates.reverse()
    candidates.append(text)

    for candidate in candidates:
        if not candidate.strip():
            continue
        try:
            parsed = json.loads(repair_json(candidate))
        except (ValueError, TypeError):
            continue
        if isinstance(parsed, dict) and ("mappings" in parsed or "unmatched_columns" in parsed):
            return parsed

    raise ProposalParseError(
        "The agent's reply contained no JSON object with a 'mappings' key. "
        f"Reply began: {text[:400]!r}"
    )


def _coerce_confidence(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    # Models occasionally answer in percent despite the instruction.
    if number > 1.0:
        number = number / 100.0
    return min(1.0, max(0.0, number))


def parse_proposal(text: str, headers: list[str]) -> MappingProposal:
    """Validate and normalise a raw agent reply against the file's real headers.

    Trusting the model's self-report here would let a hallucinated column or a
    doubly-mapped canonical field through to `/validate`, where it would surface
    as a confusing 400 rather than as the agent's mistake. Everything the model
    said is checked against the headers we actually parsed.
    """
    payload = _extract_json_block(text)
    known_headers = {header: index for index, header in enumerate(headers)}

    mappings: list[ColumnMapping] = []
    claimed_fields: set[str] = set()
    placed: set[str] = set()

    raw_mappings = payload.get("mappings")
    for item in raw_mappings if isinstance(raw_mappings, list) else []:
        if not isinstance(item, dict):
            continue
        raw_column = str(item.get("raw_column", "")).strip()
        canonical_field = str(item.get("canonical_field", "")).strip()

        if raw_column not in known_headers:
            logger.warning("Agent proposed a column not present in the file: %r", raw_column)
            continue
        if canonical_field not in CANONICAL_FIELDS:
            logger.warning(
                "Agent proposed unknown canonical field %r for column %r",
                canonical_field,
                raw_column,
            )
            continue
        if raw_column in placed or canonical_field in claimed_fields:
            # /validate rejects a mapping that targets one canonical field twice,
            # so drop the later duplicate here and let it fall through to the
            # unmatched list for a human to resolve.
            logger.warning(
                "Dropping duplicate proposal %r -> %r", raw_column, canonical_field
            )
            continue

        mappings.append(
            ColumnMapping(
                raw_column=raw_column,
                canonical_field=canonical_field,
                confidence=_coerce_confidence(item.get("confidence")),
                rationale=str(item.get("rationale", "")).strip(),
            )
        )
        placed.add(raw_column)
        claimed_fields.add(canonical_field)

    unmatched: list[UnmatchedColumn] = []
    raw_unmatched = payload.get("unmatched_columns")
    for item in raw_unmatched if isinstance(raw_unmatched, list) else []:
        if isinstance(item, dict):
            raw_column = str(item.get("raw_column", "")).strip()
            reason = str(item.get("reason", "")).strip()
        else:
            raw_column, reason = str(item).strip(), ""
        if raw_column in known_headers and raw_column not in placed:
            unmatched.append(UnmatchedColumn(raw_column=raw_column, reason=reason))
            placed.add(raw_column)

    # Any column the agent forgot about is unmatched by definition — the wizard
    # must show a row for every column in the file.
    for header in headers:
        if header not in placed:
            unmatched.append(
                UnmatchedColumn(
                    raw_column=header,
                    reason="The agent did not account for this column.",
                )
            )

    urns = payload.get("prior_raw_upload_urns")
    prior_urns = [str(urn) for urn in urns if str(urn).strip()] if isinstance(urns, list) else []

    note = payload.get("prior_mapping_note")
    overall = payload.get("overall_confidence")

    return MappingProposal(
        mappings=mappings,
        unmatched_columns=unmatched,
        prior_mapping_note=str(note).strip() if note else None,
        prior_raw_upload_urns=prior_urns,
        overall_confidence=_coerce_confidence(overall) if overall is not None else None,
        narrative=_FENCED_JSON.sub("", text).strip(),
    )


# ---------------------------------------------------------------------------
# Running the agent
# ---------------------------------------------------------------------------


def _summarise(value: Any, limit: int = 600) -> str:
    try:
        text = json.dumps(value, default=str)
    except (TypeError, ValueError):
        text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


async def propose_mapping(
    *,
    tenant_guid: uuid.UUID | str,
    job_guid: uuid.UUID | str,
    filename: str,
    headers: list[str],
    sample_rows: list[list[str]],
    client: "DataHubClient | None" = None,
) -> MappingProposal:
    """Run one turn of the Data Engineer Agent and return its validated proposal.

    Nothing is persisted and nothing is written to DataHub — this only pre-fills
    what a human would otherwise type into the mapping wizard from scratch.
    """
    # Imported lazily so importing this module (and therefore the router) does not
    # pull the whole ADK runtime into every process that touches the app.
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types

    if not headers:
        raise ProposalParseError("The uploaded file has no columns to map.")

    agent = build_data_engineer_agent(client or build_client(), str(tenant_guid))

    session_service = InMemorySessionService()
    app_name = AGENT_NAME
    user_id = str(tenant_guid)
    session_id = f"import-{job_guid}"
    await session_service.create_session(
        app_name=app_name, user_id=user_id, session_id=session_id
    )

    runner = Runner(app_name=app_name, agent=agent, session_service=session_service)
    message = types.Content(
        role="user",
        parts=[
            types.Part(
                text=build_prompt(
                    tenant_guid=tenant_guid,
                    job_guid=job_guid,
                    filename=filename,
                    headers=headers,
                    sample_rows=sample_rows,
                )
            )
        ],
    )

    tool_calls: list[ToolCall] = []
    # Keyed by the call's own id, not its tool name: the model routinely fires two
    # calls to the *same* tool in one turn (e.g. list_schema_fields for both
    # app_nwms_product and app_nwms_inventory), and a name-keyed dict would let the
    # second call's args silently clobber the first's before either result lands.
    pending_args: dict[str, dict[str, Any]] = {}
    final_text = ""
    steps = 0

    logger.info(
        "Data Engineer Agent (%s) proposing a mapping for job %s (%d columns)",
        MODEL,
        job_guid,
        len(headers),
    )

    async for event in runner.run_async(
        user_id=user_id, session_id=session_id, new_message=message
    ):
        steps += 1
        if steps > MAX_AGENT_STEPS:
            logger.warning("Agent exceeded %d steps for job %s; stopping", MAX_AGENT_STEPS, job_guid)
            break

        for part in (event.content.parts if event.content and event.content.parts else []):
            if part.function_call:
                call_id = part.function_call.id or part.function_call.name
                pending_args[call_id] = dict(part.function_call.args or {})
                logger.info(
                    "  tool call  %s(%s)",
                    part.function_call.name,
                    _summarise(part.function_call.args, 300),
                )
            if part.function_response:
                call_id = part.function_response.id or part.function_response.name
                name = part.function_response.name
                preview = _summarise(part.function_response.response)
                tool_calls.append(
                    ToolCall(
                        tool=name,
                        args=pending_args.pop(call_id, {}),
                        result_preview=preview,
                    )
                )
                logger.info("  tool result %s -> %s", name, preview[:300])

        if event.is_final_response() and event.content and event.content.parts:
            final_text = "".join(part.text or "" for part in event.content.parts)

    if not final_text.strip():
        raise ProposalParseError("The agent produced no final response.")

    proposal = parse_proposal(final_text, headers)
    proposal.tool_calls = tool_calls

    logger.info(
        "Proposal for job %s: %d mapped, %d unmatched, %d tool calls, prior uploads: %s",
        job_guid,
        len(proposal.mappings),
        len(proposal.unmatched_columns),
        len(tool_calls),
        proposal.prior_raw_upload_urns or "none",
    )
    return proposal
