"""The one entry point the service layer has into the GRN Data Engineer Agent.

Everything ADK — Runner, session service, event stream, prompt assembly, response
parsing — is hidden behind `propose_grn_mapping()`. Callers hand over a column
preview and get back a validated `GrnMappingProposal`; nothing else in the app
imports `google.adk`.

Structurally a sibling of `propose_mapping.py`, not a caller of it: the two share
the ADK plumbing *pattern* but not a line of business logic, because a
goods-receipt line and an inventory row are different things with different
canonical fields, different datasets to ground against, and — only here — a
second question about SKUs the tenant has never seen.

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

from app.agents.data_engineer.grn_agent import (
    AGENT_NAME,
    MODEL,
    build_grn_data_engineer_agent,
)
from app.agents.datahub_client import build_client
from app.schemas.app_nwms_grn_import_job_schema import CANONICAL_FIELDS

if TYPE_CHECKING:  # pragma: no cover - typing only
    from datahub.sdk.main_client import DataHubClient

logger = logging.getLogger(__name__)

# How many sample values per column go into the prompt. Enough for the model to
# tell a batch number from a bin code, few enough to keep the prompt small and to
# avoid shipping a customer's whole delivery note to the model.
SAMPLE_VALUES_PER_COLUMN = 5

# How many of the tenant's existing SKUs go into the prompt. The list is context
# for one judgement only — does an unfamiliar code look like a new product or
# like a typo of a familiar one — and a few dozen examples establish the tenant's
# SKU shape as well as a few thousand would, at a fraction of the prompt.
KNOWN_SKU_SAMPLE = 60

# Guard against a runaway tool loop inside a request-scoped endpoint.
MAX_AGENT_STEPS = 24

# The only two answers the real CommitRequest contract accepts.
UNKNOWN_SKU_ACTIONS = ("create", "skip")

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


class UnknownSkuProposal(BaseModel):
    """The agent's recommended answer to one unknown-SKU question.

    Keyed by SKU, not by row: the same unknown SKU can appear on many rows, and
    the authoritative row numbers only exist once `/validate` has streamed the
    whole file. The service fills `rows` in from what it knows; the agent's job
    is the judgement, not the bookkeeping.

    `action` is constrained to the two the wizard can actually carry out. A
    "point it at this existing product instead" option does not exist in the
    contract, so the agent expressing that intent has to do it as `skip` plus a
    rationale naming the SKU it thinks was meant.
    """

    sku: str
    action: str
    rationale: str = ""
    rows: list[int] = Field(default_factory=list)


class ToolCall(BaseModel):
    """One read-only DataHub tool call the agent made, and what came back.

    Kept on the proposal rather than only in the logs because it is the evidence
    for agent_specifications.md §2's definition of done: that a later import is
    *visibly* informed by an earlier one.
    """

    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    result_preview: str = ""


class GrnMappingProposal(BaseModel):
    """What the agent proposes. Nothing here is persisted until a human confirms."""

    mappings: list[ColumnMapping] = Field(default_factory=list)
    unmatched_columns: list[UnmatchedColumn] = Field(default_factory=list)
    unknown_sku_proposals: list[UnknownSkuProposal] = Field(default_factory=list)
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

    def as_unknown_sku_resolutions(self) -> dict[int, str]:
        """The proposal in the `{row: action}` shape /commit takes.

        Expanded from the per-SKU proposals using whatever rows the service
        attached. Empty when no unknown-SKU proposals were asked for, which is
        exactly the body /commit already treats as "skip everything unresolved".
        """
        return {
            row: proposal.action
            for proposal in self.unknown_sku_proposals
            for row in proposal.rows
        }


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


def _known_sku_block(known_skus: list[str], total_known: int) -> str:
    if not known_skus:
        return (
            "This tenant has no products yet, so every SKU in the file is new. "
            "Judge each one on whether it is a well-formed code with a plausible "
            "name beside it."
        )
    listed = ", ".join(f"`{sku}`" for sku in known_skus)
    suffix = (
        f" (a sample of {total_known} in total)" if total_known > len(known_skus) else ""
    )
    return f"SKUs this tenant already has{suffix}: {listed}"


def build_prompt(
    *,
    tenant_guid: uuid.UUID | str,
    job_guid: uuid.UUID | str,
    filename: str,
    headers: list[str],
    sample_rows: list[list[str]],
    po_number: str | None = None,
    known_skus: list[str] | None = None,
    total_known_skus: int = 0,
) -> str:
    """Assemble the user turn.

    The PO line is stated as fact rather than as an instruction — the *behaviour*
    it implies is already baked into which instruction variant the agent was
    built with, and repeating "so don't propose unknown SKUs" here would just be
    a second, weaker copy of it.
    """
    if po_number:
        po_line = (
            f"Linked purchase order: {po_number}. Every line in this file will be "
            "matched against it, and a SKU that is not on it becomes a receiving "
            "exception held back for a human."
        )
        sku_context = ""
    else:
        po_line = "Linked purchase order: none — this is an off-PO/ad-hoc receipt."
        sku_context = "\n\n" + _known_sku_block(
            known_skus or [], total_known_skus or len(known_skus or [])
        )

    return f"""\
A new goods-receipt file has been uploaded and is waiting on a column mapping.

Tenant:   {tenant_guid}
Job:      {job_guid}
Filename: {filename}
{po_line}

Columns detected in the file, with sample values from the first rows:

{_column_preview(headers, sample_rows)}{sku_context}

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


def _parse_unknown_sku_proposals(payload: dict[str, Any]) -> list[UnknownSkuProposal]:
    """Validate the per-SKU create/skip recommendations.

    Anything outside the two-value contract is dropped rather than coerced. A
    model that answers "map_to_existing" has proposed something the wizard cannot
    do, and silently rewriting that to `create` would invent a product on the
    strength of a recommendation the agent did not make.
    """
    raw = payload.get("unknown_sku_proposals")
    proposals: list[UnknownSkuProposal] = []
    seen: set[str] = set()

    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        sku = str(item.get("sku", "")).strip()
        action = str(item.get("action", "")).strip().lower()
        if not sku or sku in seen:
            continue
        if action not in UNKNOWN_SKU_ACTIONS:
            logger.warning(
                "Dropping unknown-SKU proposal for %r: action %r is not one of %s",
                sku,
                action,
                UNKNOWN_SKU_ACTIONS,
            )
            continue
        proposals.append(
            UnknownSkuProposal(
                sku=sku,
                action=action,
                rationale=str(item.get("rationale", "")).strip(),
            )
        )
        seen.add(sku)

    return proposals


def parse_proposal(
    text: str, headers: list[str], *, propose_unknown_skus: bool = True
) -> GrnMappingProposal:
    """Validate and normalise a raw agent reply against the file's real headers.

    Trusting the model's self-report here would let a hallucinated column or a
    doubly-mapped canonical field through to `/validate`, where it would surface
    as a confusing 400 rather than as the agent's mistake. Everything the model
    said is checked against the headers we actually parsed.

    `propose_unknown_skus=False` discards the unknown-SKU half outright rather
    than trusting the instruction to have suppressed it. When a PO is linked,
    matching owns that decision, and a stray recommendation surviving into the
    response is worse than none: the wizard would offer a human a choice that the
    match is about to overrule.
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

    unknown_skus = (
        _parse_unknown_sku_proposals(payload) if propose_unknown_skus else []
    )

    urns = payload.get("prior_raw_upload_urns")
    prior_urns = [str(urn) for urn in urns if str(urn).strip()] if isinstance(urns, list) else []

    note = payload.get("prior_mapping_note")
    overall = payload.get("overall_confidence")

    return GrnMappingProposal(
        mappings=mappings,
        unmatched_columns=unmatched,
        unknown_sku_proposals=unknown_skus,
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


async def propose_grn_mapping(
    *,
    tenant_guid: uuid.UUID | str,
    job_guid: uuid.UUID | str,
    filename: str,
    headers: list[str],
    sample_rows: list[list[str]],
    po_number: str | None = None,
    known_skus: list[str] | None = None,
    total_known_skus: int = 0,
    client: "DataHubClient | None" = None,
) -> GrnMappingProposal:
    """Run one turn of the GRN Data Engineer Agent and return its proposal.

    Nothing is persisted and nothing is written to DataHub — this only pre-fills
    what a human would otherwise type into the mapping wizard from scratch.

    A non-null `po_number` switches off the unknown-SKU half of the job in both
    directions: the agent is built from an instruction that never asks for it,
    and the parser discards it if the model volunteers it anyway.
    """
    # Imported lazily so importing this module (and therefore the router) does not
    # pull the whole ADK runtime into every process that touches the app.
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types

    if not headers:
        raise ProposalParseError("The uploaded file has no columns to map.")

    propose_unknown_skus = po_number is None

    agent = build_grn_data_engineer_agent(
        client or build_client(),
        str(tenant_guid),
        propose_unknown_skus=propose_unknown_skus,
    )

    session_service = InMemorySessionService()
    app_name = AGENT_NAME
    user_id = str(tenant_guid)
    session_id = f"grn-import-{job_guid}"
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
                    po_number=po_number,
                    known_skus=known_skus,
                    total_known_skus=total_known_skus,
                )
            )
        ],
    )

    tool_calls: list[ToolCall] = []
    # Keyed by the call's own id, not its tool name: the model routinely fires two
    # calls to the *same* tool in one turn (e.g. list_schema_fields for both
    # app_nwms_grn_item and app_nwms_product), and a name-keyed dict would let the
    # second call's args silently clobber the first's before either result lands.
    pending_args: dict[str, dict[str, Any]] = {}
    final_text = ""
    steps = 0

    logger.info(
        "GRN Data Engineer Agent (%s) proposing a mapping for job %s (%d columns, PO: %s)",
        MODEL,
        job_guid,
        len(headers),
        po_number or "none",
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

    proposal = parse_proposal(
        final_text, headers, propose_unknown_skus=propose_unknown_skus
    )
    proposal.tool_calls = tool_calls

    logger.info(
        "GRN proposal for job %s: %d mapped, %d unmatched, %d unknown-SKU calls, "
        "%d tool calls, prior uploads: %s",
        job_guid,
        len(proposal.mappings),
        len(proposal.unmatched_columns),
        len(proposal.unknown_sku_proposals),
        len(tool_calls),
        proposal.prior_raw_upload_urns or "none",
    )
    return proposal
