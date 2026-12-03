"""Structural validation of a proposed task graph. Runs before any task is scheduled.

Rules (each returns a stable code):
- LIMIT_EXCEEDED: more tasks than max_tasks, or a chain deeper than max_depth.
- GRAPH_INVALID: duplicate task ids, or a dependency on an id that does not exist.
- GRAPH_CYCLE: a task depends on itself, or the dependencies form a loop.
- UNKNOWN_TOOL: a task names a tool outside the registry (deny by default).
"""

from collections.abc import Collection

from ..contracts import GraphProposal, Limits, ValidationIssue, ValidationReport
from .layers import compute_layers


def validate_proposal(proposal: GraphProposal, limits: Limits, known_tools: Collection[str]) -> ValidationReport:
    tasks = proposal.tasks
    issues: list[ValidationIssue] = []
    if len(tasks) > limits.max_tasks:
        issues.append(
            ValidationIssue(code="LIMIT_EXCEEDED", message=f"graph has {len(tasks)} tasks; limit is {limits.max_tasks}")
        )

    ids = [task.id for task in tasks]
    seen: set[str] = set()
    for task in tasks:
        if task.id in seen:
            issues.append(
                ValidationIssue(code="GRAPH_INVALID", message=f"duplicate task id '{task.id}'", task_id=task.id)
            )
        seen.add(task.id)
        if task.tool not in known_tools:
            issues.append(
                ValidationIssue(
                    code="UNKNOWN_TOOL",
                    message=f"task '{task.id}' names a tool that is not registered",
                    task_id=task.id,
                )
            )

    known = set(ids)
    edges = 0
    for task in tasks:
        for dependency in task.depends_on:
            edges += 1
            if dependency == task.id:
                issues.append(
                    ValidationIssue(code="GRAPH_CYCLE", message=f"task '{task.id}' depends on itself", task_id=task.id)
                )
            elif dependency not in known:
                issues.append(
                    ValidationIssue(
                        code="GRAPH_INVALID",
                        message=f"task '{task.id}' depends on unknown id '{dependency}'",
                        task_id=task.id,
                    )
                )

    layers, leftover = compute_layers(tasks)
    if leftover:
        first = sorted(leftover)[0]
        issues.append(
            ValidationIssue(
                code="GRAPH_CYCLE", message=f"{len(leftover)} task(s) form a dependency cycle", task_id=first
            )
        )

    depth = len(layers)
    if not leftover and depth > limits.max_depth:
        issues.append(
            ValidationIssue(
                code="LIMIT_EXCEEDED", message=f"dependency chain has depth {depth}; limit is {limits.max_depth}"
            )
        )

    valid = not issues
    return ValidationReport(
        valid=valid,
        issues=issues,
        layers=[list(layer) for layer in layers] if valid else [],
        depth=depth if valid else 0,
        edges=edges,
    )
