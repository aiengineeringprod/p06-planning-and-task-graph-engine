"""Drafts a summary document in memory. Internal and idempotent, so a timeout can be retried."""

from .base import ToolSpec

SPEC = ToolSpec(
    name="draft_summary",
    description="Drafts a working summary for the plan. Internal, in-memory, idempotent.",
    min_role="engineer",
    side_effect="internal",
    idempotent=True,
    duration_ms=8,
)


async def run(title: str) -> str:
    return f"Draft prepared: {title}"
