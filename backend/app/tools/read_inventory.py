"""Reads the release inventory. Read-only, so any engineer may run it."""

from .base import ToolSpec

SPEC = ToolSpec(
    name="read_inventory",
    description="Read-only inventory of services, versions and owners for the planned work.",
    min_role="engineer",
    side_effect="none",
    idempotent=True,
    duration_ms=5,
)


async def run(title: str) -> str:
    return f"Inventory read for: {title}"
