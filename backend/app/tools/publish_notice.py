"""Publishes a notice to an external channel. Side-effecting: an operator must hold the role.

A timeout here cannot prove whether the notice was sent, so the engine records
unknown_outcome and never retries it automatically.
"""

from .base import ToolSpec

SPEC = ToolSpec(
    name="publish_notice",
    description="Publishes a notice to an external channel. Operator only; not retried on timeout.",
    min_role="operator",
    side_effect="external",
    idempotent=False,
    duration_ms=12,
)


async def run(title: str) -> str:
    return f"Notice published: {title}"
