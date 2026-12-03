"""Deterministic planner. Returns a named template, or a deliberately broken proposal for
adversarial scenarios so the validator's rejections can be tested end to end.
"""

import json
from functools import lru_cache
from importlib import resources

from ..contracts import GraphProposal, TaskSpec

VERSION = "fixture-templates-v1"


@lru_cache(maxsize=1)
def _catalogue() -> dict:
    return json.loads(resources.files("app.data").joinpath("templates.json").read_text())


def template_names() -> list[str]:
    return list(_catalogue())


def template_info() -> list[dict]:
    return [
        {"name": name, "description": entry["description"], "proposal": entry["proposal"]}
        for name, entry in _catalogue().items()
    ]


def propose(template: str, scenario: str) -> GraphProposal:
    if scenario == "cyclic_proposal":
        return GraphProposal(
            tasks=[
                TaskSpec(id="inventory", title="Read release inventory", tool="read_inventory"),
                TaskSpec(id="draft", title="Draft release notes", tool="draft_summary", depends_on=["verify"]),
                TaskSpec(id="verify", title="Run verification checks", tool="verify_checks", depends_on=["draft"]),
            ]
        )
    if scenario == "unknown_tool":
        return GraphProposal(
            tasks=[
                TaskSpec(id="inventory", title="Read release inventory", tool="read_inventory"),
                TaskSpec(
                    id="shell", title="Run an arbitrary shell command", tool="shell_exec", depends_on=["inventory"]
                ),
            ]
        )
    entry = _catalogue()[template]
    return GraphProposal.model_validate(entry["proposal"])
