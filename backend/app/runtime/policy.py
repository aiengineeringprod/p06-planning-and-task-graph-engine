"""Least-privilege gate. Deny by default; checked again immediately before every tool attempt.

The gate uses only the authenticated role and the registry. Nothing the model proposes can
grant a role, and a tool name the registry does not know is refused.
"""

from dataclasses import dataclass

from ..contracts import POLICY_VERSION
from ..tools.registry import REGISTRY

ROLE_RANK = {"engineer": 1, "operator": 2}


@dataclass(frozen=True)
class Decision:
    allowed: bool
    code: str | None
    reason: str
    policy_version: str = POLICY_VERSION


def authorize_tool(role: str, tool_name: str) -> Decision:
    module = REGISTRY.get(tool_name)
    if module is None:
        return Decision(False, "UNKNOWN_TOOL", "tool is not registered")
    if ROLE_RANK.get(role, 0) < ROLE_RANK[module.SPEC.min_role]:
        return Decision(False, "POLICY_DENIED", f"tool requires the {module.SPEC.min_role} role")
    return Decision(True, None, "allowed")
