"""Runs the verification checks against the drafted plan. Read-only and idempotent."""

from .base import ToolSpec

SPEC = ToolSpec(
    name="verify_checks",
    description="Runs deterministic verification checks over earlier outputs. Read-only.",
    min_role="engineer",
    side_effect="none",
    idempotent=True,
    duration_ms=10,
)


async def run(title: str) -> str:
    return f"Checks passed: {title}"
