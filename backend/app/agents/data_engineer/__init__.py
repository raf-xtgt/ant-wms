"""Agent 1 — the Data Engineer Agent (agent_specifications.md §2).

Two sibling agents live here, one per upload pipeline: `propose_mapping()` maps
an inventory file onto `app_nwms_product`/`app_nwms_inventory`, and
`propose_grn_mapping()` maps a goods-receipt file onto `app_nwms_grn_item`. They
share the ADK plumbing pattern and nothing else — see `grn_agent.py` for why
that is deliberate.

Those two functions are the only things the service layer imports from here.
"""

from app.agents.data_engineer.grn_propose_mapping import (
    GrnMappingProposal,
    UnknownSkuProposal,
    propose_grn_mapping,
)
from app.agents.data_engineer.grn_propose_mapping import (
    ProposalParseError as GrnProposalParseError,
)
from app.agents.data_engineer.propose_mapping import (
    ColumnMapping,
    MappingProposal,
    ProposalParseError,
    ToolCall,
    UnmatchedColumn,
    propose_mapping,
)

__all__ = [
    "ColumnMapping",
    "GrnMappingProposal",
    "GrnProposalParseError",
    "MappingProposal",
    "ProposalParseError",
    "ToolCall",
    "UnknownSkuProposal",
    "UnmatchedColumn",
    "propose_grn_mapping",
    "propose_mapping",
]
