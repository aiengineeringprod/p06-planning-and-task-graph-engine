"""Planner dispatch. Every planner returns a proposal; none of them executes anything.

The proposal is then validated by graph/validate.py before it is accepted, whichever planner
produced it. Planner output is untrusted input.
"""

from dataclasses import dataclass

import httpx

from ..config import Settings
from ..contracts import GraphProposal, RunRequest
from . import azure_openai, fixture, supplied


@dataclass(frozen=True)
class PlanResult:
    proposal: GraphProposal
    planner_version: str


async def plan(body: RunRequest, settings: Settings, client: httpx.AsyncClient | None) -> PlanResult:
    if body.planner == "fixture":
        return PlanResult(fixture.propose(body.template or "release_checklist", body.scenario), fixture.VERSION)
    if body.planner == "supplied":
        return PlanResult(supplied.propose(body.proposal), supplied.VERSION)
    return PlanResult(await azure_openai.propose(body.goal, settings, client), azure_openai.VERSION)
