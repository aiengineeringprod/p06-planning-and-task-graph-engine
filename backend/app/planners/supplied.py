"""Caller-supplied proposal. Accepted only after validation; the caller cannot set identity here."""

from ..contracts import GraphProposal

VERSION = "supplied-v1"


def propose(proposal: GraphProposal | None) -> GraphProposal:
    if proposal is None:
        raise ValueError("supplied planner requires a proposal")
    return proposal
