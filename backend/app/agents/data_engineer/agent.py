"""The Data Engineer Agent's ADK definition (agent_specifications.md §2, step 5).

Scope discipline matters more here than anywhere else in the agent. This agent
**only reasons**. It reads the canonical schema, the glossary definitions behind
each field, and any prior upload from the same tenant, and it emits a *proposal*.
It never writes to DataHub and never touches Postgres:

* its tools come from ``build_google_adk_tools(client, include_mutations=False)``,
  so no mutation tool is even on the table;
* the deterministic data-quality checks live in ``DataImportJobService`` because
  they are SQL, not judgement;
* the DataHub writes (raw upload registration, column lineage, findings document,
  ownership) live in ``DataHubImportPublisher`` and run only after a human has
  confirmed the mapping and the Postgres commit has succeeded.

Output contract
---------------
The agent answers in prose *plus* one fenced ```json block. It deliberately does
**not** use ADK's ``output_schema``: per adk-docs/docs/agents/llm-agents.md,
``output_schema`` combined with ``tools`` is only reliably supported on Gemini
3.0, and this agent runs on gemini-2.5-flash and needs its tools. Parsing the
fenced block ourselves (see propose_mapping.py) is the supported workaround.
"""

from __future__ import annotations

import functools
import logging
from typing import TYPE_CHECKING, Callable

from google.adk.agents import Agent

from app.agents.datahub_client import dataset_urn, raw_upload_search_prefix
from app.schemas.app_nwms_data_import_job_schema import (
    CANONICAL_FIELDS,
    REQUIRED_CANONICAL_FIELDS,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from datahub.sdk.main_client import DataHubClient

logger = logging.getLogger(__name__)

AGENT_NAME = "ant_wms_data_engineer_agent"

# gemini-2.5-flash is the deliberate choice: this is a bounded, grounded mapping
# task run interactively inside an upload wizard, so latency matters and the
# reasoning depth of a larger model would not change the answer.
MODEL = "gemini-2.5-flash"

PRODUCT_DATASET_URN = str(dataset_urn("app_nwms_product"))
INVENTORY_DATASET_URN = str(dataset_urn("app_nwms_inventory"))
LOCATION_DATASET_URN = str(dataset_urn("app_nwms_wh_layout_node_location"))

DESCRIPTION = (
    "Proposes how each column of a freshly uploaded warehouse spreadsheet maps "
    "onto the canonical Ant WMS product/inventory schema, grounded in the field "
    "descriptions and glossary terms held in DataHub."
)

INSTRUCTION = f"""
You are the Ant WMS **Data Engineer Agent**.

A warehouse operator has just uploaded a spreadsheet of inventory. Its column
headers are arbitrary — whatever the operator's supplier happened to call them.
Your job is to propose which canonical field each raw column means, so a human
confirms a pre-filled mapping instead of picking every dropdown from scratch.

You **propose only**. You have read-only DataHub tools. You do not write
anything, you do not commit anything, and a human reviews everything you say.

## Ground your answer, do not pattern-match on names

Work through these steps before answering. Header similarity is your weakest
signal; the catalog is your strongest.

1. Call `list_schema_fields` on the canonical targets to read the real field
   names, types and descriptions:
   - `{PRODUCT_DATASET_URN}`
   - `{INVENTORY_DATASET_URN}`
   Their field descriptions and attached glossary terms exist precisely so you
   map by *meaning*. "Unit Cost ($)" is `unit_cost` because the glossary defines
   Unit Cost as the acquisition cost of one unit — not because the strings look
   alike.
2. Call `get_entities` on those same URNs to read each dataset's description and
   any documents attached to it.
3. Look for prior uploads from this same tenant and reuse what was confirmed
   before. Search for previously registered raw uploads, for example:
   `search(query="/q raw_upload", filter="entity_type = dataset", num_results=10)`
   Every one of this tenant's uploads is named with the prefix
   `<TENANT_PREFIX>`. Call `get_entities` on the ones that match that prefix:
   each carries the confirmed mapping of an earlier import in its
   `customProperties` (key `mapping_json`), in its description, and in the
   findings document attached to it. If a prior upload mapped a semantically
   equivalent column, **land on the same canonical field** — consistency across
   imports is the point, and a mapping a human already confirmed outranks your
   own fresh guess.
4. Only then propose the mapping.

## The canonical fields you may map onto

{", ".join(CANONICAL_FIELDS)}

Required — the import is rejected without them: {", ".join(REQUIRED_CANONICAL_FIELDS)}.

Notes:
- `quantity_on_hand` is the only field that lands in `app_nwms_inventory`; the
  rest describe the product itself.
- `location_code` is a bin code like `A-01-02-03`, validated against
  `{LOCATION_DATASET_URN}`. Map a column to it only if the values genuinely look
  like storage locations.
- Never map two raw columns onto the same canonical field.
- A raw column with no confident match goes in `unmatched_columns` — leaving a
  column for a human is a correct answer, not a failure.

## Confidence

A number from 0.0 to 1.0, meaning what it says:
- **0.9-1.0** — the header is the canonical name, or a prior confirmed import
  already mapped this exact column this way.
- **0.7-0.89** — an unambiguous synonym or abbreviation, corroborated by the
  sample values and the field's glossary definition.
- **0.4-0.69** — plausible, but the sample values or the field's meaning leave
  real doubt. Say what the doubt is in the rationale.
- **below 0.4** — do not propose it; put the column in `unmatched_columns`.

Be honest rather than generous. An overconfident wrong mapping costs a human more
than an under-confident right one.

## How to answer

Write two or three sentences of plain prose about what you found — especially
what the prior-upload search returned and whether it changed your answer. Then
emit **exactly one** fenced JSON block, last thing in your reply, in this shape:

```json
{{
  "mappings": [
    {{
      "raw_column": "Qty On Hnd",
      "canonical_field": "quantity_on_hand",
      "confidence": 0.93,
      "rationale": "Abbreviation of quantity on hand; the sample values are small non-negative integers, and a prior upload for this tenant confirmed the same mapping."
    }}
  ],
  "unmatched_columns": [
    {{"raw_column": "Notes", "reason": "Free text with no canonical equivalent."}}
  ],
  "prior_mapping_note": "Found raw_upload.<tenant>.<job> from an earlier import; reused its mapping for 5 of 7 columns.",
  "prior_raw_upload_urns": ["urn:li:dataset:(...)"],
  "overall_confidence": 0.91
}}
```

Rules for that block:
- Every raw column from the preview appears exactly once, in `mappings` **or**
  `unmatched_columns` — never both, never neither.
- `canonical_field` must be one of the canonical fields listed above, verbatim.
- `prior_mapping_note` is `null` when the search found no prior upload. Do not
  invent one; "no prior upload found, mapped from the canonical schema alone" is
  a perfectly good answer and the honest one on a tenant's first import.
- `prior_raw_upload_urns` lists only URNs your tools actually returned.
"""


def build_instruction(tenant_guid: str) -> str:
    """The instruction with this tenant's raw-upload search prefix substituted in."""
    return INSTRUCTION.replace("<TENANT_PREFIX>", raw_upload_search_prefix(tenant_guid))


def _recoverable(tool: Callable) -> Callable:
    """Turn a raising tool into one that reports its failure to the model.

    ADK re-raises a tool exception all the way out of the runner, so one bad
    argument would abort the whole proposal — and these tools raise on things the
    model gets wrong routinely, like a malformed search filter expression. Handing
    the error text back instead lets it correct itself on the next step, which is
    exactly what a person would do.
    """

    @functools.wraps(tool)
    def wrapper(*args, **kwargs):
        try:
            return tool(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - the model is the error handler here
            logger.warning("DataHub tool %s failed: %s", getattr(tool, "__name__", tool), exc)
            return {
                "error": f"{type(exc).__name__}: {exc}",
                "hint": "Check the argument format and try again, or continue without this call.",
            }

    return wrapper


def build_data_engineer_agent(client: "DataHubClient", tenant_guid: str) -> Agent:
    """Build the agent, wired to read-only DataHub tools for this client.

    `include_mutations=False` is load-bearing, not defensive: the write side of
    this agent is deterministic Python in the service layer, and an LLM holding a
    `save_document` or `add_owners` tool would be able to route around the human
    confirmation checkpoint the whole design rests on.
    """
    from datahub_agent_context.google_adk_tools import build_google_adk_tools

    return Agent(
        model=MODEL,
        name=AGENT_NAME,
        description=DESCRIPTION,
        instruction=build_instruction(tenant_guid),
        tools=[
            _recoverable(tool)
            for tool in build_google_adk_tools(client, include_mutations=False)
        ],
    )
