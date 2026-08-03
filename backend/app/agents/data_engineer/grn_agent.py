"""The GRN upload's ADK agent definition (agent_specifications.md §2, step 5).

The same shape as the inventory mapping agent in `agent.py` — read-only DataHub
tools, propose-only scope, one fenced JSON block as the output contract — but a
different target and a different second question.

Deliberately a separate agent rather than a parameter on the inventory one. The
two share no business logic: a goods-receipt line is a *movement* (a quantity
arriving in a batch, on a date, against an expectation), while an inventory row
is a *state*. Their canonical fields barely overlap, the datasets to ground
against are different, and only this one has to reason about a purchase order.
`raw_upload_dataset_urn()` is the single piece of pure URN infrastructure worth
sharing directly, and it is shared by import rather than by inheritance.

Scope discipline is identical and equally load-bearing. This agent **only
reasons**: its tools come from `build_google_adk_tools(client,
include_mutations=False)`, the deterministic row checks live in
`GrnImportJobService`, and the DataHub writes live in
`DataHubGrnImportPublisher` and run only after a human has confirmed the mapping
and the Postgres commit has succeeded.

Output contract
---------------
Prose *plus* one fenced ```json block, for the reason spelled out in `agent.py`:
per adk-docs/docs/agents/llm-agents.md, ADK's `output_schema` combined with
`tools` is only reliably supported on Gemini 3.0, and this agent runs on
gemini-2.5-flash and needs its tools.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from google.adk.agents import Agent

from app.agents.data_engineer.agent import _recoverable
from app.agents.datahub_client import dataset_urn, raw_upload_search_prefix
from app.schemas.app_nwms_grn_import_job_schema import (
    CANONICAL_FIELDS,
    REQUIRED_CANONICAL_FIELDS,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from datahub.sdk.main_client import DataHubClient

logger = logging.getLogger(__name__)

AGENT_NAME = "ant_wms_grn_data_engineer_agent"

# Same reasoning as the inventory agent: a bounded, grounded mapping task run
# interactively inside an upload wizard, where latency matters and a larger
# model's extra depth would not change the answer.
MODEL = "gemini-2.5-flash"

GRN_ITEM_DATASET_URN = str(dataset_urn("app_nwms_grn_item"))
GRN_DATASET_URN = str(dataset_urn("app_nwms_grn"))
PRODUCT_DATASET_URN = str(dataset_urn("app_nwms_product"))
LOCATION_DATASET_URN = str(dataset_urn("app_nwms_wh_layout_node_location"))

DESCRIPTION = (
    "Proposes how each column of a freshly uploaded goods-receipt spreadsheet "
    "maps onto the canonical Ant WMS GRN line schema, grounded in the field "
    "descriptions and glossary terms held in DataHub."
)

# The two halves of the reply, kept apart so the second can be suppressed
# wholesale when a PO is linked (see build_instruction).
_UNKNOWN_SKU_SECTION = """
## The second question: SKUs this tenant has never seen

This upload is **not** linked to a purchase order, so nothing downstream will
decide what to do about a SKU that does not resolve to an existing product. The
human is asked, per SKU, to either **create** the product or **skip** every row
carrying it. Propose the answer.

You are given the SKUs this tenant already has. For each SKU in the file that is
not among them, decide:

- **create** — it reads as a genuine new product: a well-formed code in the same
  family or format as the tenant's existing SKUs, with a plausible product name
  beside it in the file.
- **skip** — it reads as a mistake: a near-miss of an existing SKU (a
  transposition, a case or separator difference, a trailing character), a
  placeholder like `N/A` or `TBD`, or a value that does not look like a SKU at
  all.

Those two are the *only* answers. There is no option to point an unknown SKU at
an existing product, so never propose one — say **skip** and explain which
existing SKU you think it was meant to be, and the human will fix the file.

Put them in `unknown_sku_proposals`, keyed by SKU:

```json
  "unknown_sku_proposals": [
    {"sku": "WDG-4410", "action": "create", "rationale": "Same WDG-#### format as 40 existing SKUs, named 'Widget 4410' in the file."},
    {"sku": "WDG-441O", "action": "skip", "rationale": "Letter O where every other WDG code has a digit; almost certainly a typo of WDG-4410."}
  ],
```
"""

_NO_UNKNOWN_SKU_SECTION = """
## Do not propose anything about unknown SKUs

This upload **is** linked to a purchase order, so the unknown-SKU question is
already answered deterministically and not by you: a received SKU that is not on
the PO becomes a `receiving_exception`, is held back from creating stock, and
waits for a human. Nothing will read a create-or-skip recommendation from you
here.

Return `"unknown_sku_proposals": []` and say nothing about unknown SKUs in your
prose. Map the columns; that is the whole job on this upload.
"""


def _instruction(*, propose_unknown_skus: bool) -> str:
    unknown_sku_section = (
        _UNKNOWN_SKU_SECTION if propose_unknown_skus else _NO_UNKNOWN_SKU_SECTION
    )
    return f"""
You are the Ant WMS **GRN Data Engineer Agent**.

A warehouse operator has just uploaded a spreadsheet of goods received at the
dock — a delivery note, a packing list, a supplier's own export. Its column
headers are arbitrary: whatever that supplier happened to call them. Your job is
to propose which canonical goods-receipt field each raw column means, so a human
confirms a pre-filled mapping instead of picking every dropdown from scratch.

You **propose only**. You have read-only DataHub tools. You do not write
anything, you do not commit anything, and a human reviews everything you say.

## Ground your answer, do not pattern-match on names

Work through these steps before answering. Header similarity is your weakest
signal; the catalog is your strongest.

1. Call `list_schema_fields` on the canonical targets to read the real field
   names, types and descriptions:
   - `{GRN_ITEM_DATASET_URN}` — the goods-receipt line itself
   - `{PRODUCT_DATASET_URN}` — what a `sku` resolves to
   Their field descriptions and attached glossary terms exist precisely so you
   map by *meaning*. A column called "Received" is `quantity_received` because
   the glossary defines it as the quantity physically accepted at the dock — not
   because the strings look alike.
2. Call `get_entities` on those same URNs to read each dataset's description and
   any documents attached to it.
3. Look for prior goods-receipt uploads from this same tenant and reuse what was
   confirmed before. Search for previously registered raw uploads, for example:
   `search(query="/q raw_upload", filter="entity_type = dataset", num_results=10)`
   Every one of this tenant's uploads is named with the prefix
   `<TENANT_PREFIX>`. Call `get_entities` on the ones that match that prefix:
   each carries the confirmed mapping of an earlier import in its
   `customProperties` (key `mapping_json`), in its description, and in the
   findings document attached to it. Prefer the ones whose `import_kind` is
   `grn` — an inventory upload's mapping is about product *state*, not about a
   delivery — but a semantically equivalent column mapped by either is worth
   more than your own fresh guess. **Land on the same canonical field** when one
   applies; consistency across imports is the point.
4. Only then propose the mapping.

## The canonical fields you may map onto

{", ".join(CANONICAL_FIELDS)}

Required — the import is rejected without them: {", ".join(REQUIRED_CANONICAL_FIELDS)}.

Notes, because several of these are easy to confuse on a delivery note:
- `quantity_received` is what physically arrived. A delivery note often also
  carries an *ordered* or *expected* quantity in a neighbouring column — that is
  **not** this field. If two quantity columns are present, map the one that
  means "what we actually got" and leave the other unmatched, saying why.
- `batch_number` is the supplier's lot/batch identifier for the goods, not the
  delivery note's own document number and not a line number.
- `expiration_date` is the goods' shelf-life date. A delivery, receipt or
  manufacture date is **not** this field.
- `product_name` is only ever consulted when a SKU has to be created, so a
  descriptive text column is worth mapping even though it changes nothing for a
  SKU that already exists.
- `location_code` is a bin code like `A-01-02-03`, validated against
  `{LOCATION_DATASET_URN}`. Map a column to it only if the values genuinely look
  like storage locations. A supplied bin means the line skips the unallocated
  putaway state, so a wrong guess here misroutes real stock.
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
{unknown_sku_section}
## How to answer

Write two or three sentences of plain prose about what you found — especially
what the prior-upload search returned and whether it changed your answer. Then
emit **exactly one** fenced JSON block, last thing in your reply, in this shape:

```json
{{
  "mappings": [
    {{
      "raw_column": "Qty Recd",
      "canonical_field": "quantity_received",
      "confidence": 0.93,
      "rationale": "Abbreviation of quantity received; the sample values are small positive integers and sit beside a separate 'Qty Ordered' column, so this is the delivered figure."
    }}
  ],
  "unmatched_columns": [
    {{"raw_column": "Pallet ID", "reason": "Handling unit, not a canonical goods-receipt field."}}
  ],
  "unknown_sku_proposals": [],
  "prior_mapping_note": "Found raw_upload.<tenant>.<job> from an earlier GRN import; reused its mapping for 4 of 6 columns.",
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


def build_instruction(tenant_guid: str, *, propose_unknown_skus: bool) -> str:
    """The instruction with this tenant's raw-upload search prefix substituted in.

    `propose_unknown_skus` is false exactly when the job has a linked PO. It
    swaps a whole section of the instruction rather than appending a caveat: a
    model told to do something and then told not to reliably does a diluted
    version of it, and the point here is that no unknown-SKU reasoning happens at
    all when matching already owns that decision.
    """
    return _instruction(propose_unknown_skus=propose_unknown_skus).replace(
        "<TENANT_PREFIX>", raw_upload_search_prefix(tenant_guid)
    )


def build_grn_data_engineer_agent(
    client: "DataHubClient", tenant_guid: str, *, propose_unknown_skus: bool
) -> Agent:
    """Build the agent, wired to read-only DataHub tools for this client.

    `include_mutations=False` is load-bearing for the same reason it is on the
    inventory agent: the write side is deterministic Python in the service layer,
    and an LLM holding a `save_document` or `add_owners` tool could route around
    the human confirmation checkpoint this whole design rests on.
    """
    from datahub_agent_context.google_adk_tools import build_google_adk_tools

    return Agent(
        model=MODEL,
        name=AGENT_NAME,
        description=DESCRIPTION,
        instruction=build_instruction(
            tenant_guid, propose_unknown_skus=propose_unknown_skus
        ),
        tools=[
            _recoverable(tool)
            for tool in build_google_adk_tools(client, include_mutations=False)
        ],
    )
