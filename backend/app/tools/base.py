"""The tool contract. A tool declares its least-privilege role and side-effect class up front.

Tools are simulated: they produce deterministic summaries and never touch the network or disk.
A tool receives only the task title as data, never the goal, tenant or caller.
"""

from dataclasses import dataclass
from typing import Literal

from ..contracts import Role


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    min_role: Role
    side_effect: Literal["none", "internal", "external"]
    idempotent: bool
    duration_ms: int
