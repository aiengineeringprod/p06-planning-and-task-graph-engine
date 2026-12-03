"""Task state machine and ready-set selection. Every state change goes through transition().

Terminal states never move again. An illegal move raises InvalidTransition, so a bug in the
engine cannot, for example, re-run a succeeded task or report a denied task as done.
"""

from .model import TaskGraph

TERMINAL = frozenset({"succeeded", "failed", "blocked", "denied", "unknown_outcome", "cancelled"})
BAD_DEPENDENCY = frozenset({"failed", "blocked", "denied", "unknown_outcome", "cancelled"})
ALLOWED: dict[str, frozenset[str]] = {
    "pending": frozenset({"ready", "blocked", "cancelled"}),
    "ready": frozenset({"running", "denied", "blocked", "cancelled"}),
    "running": frozenset({"succeeded", "failed", "unknown_outcome", "ready", "cancelled"}),
}


class InvalidTransition(Exception):
    pass


def transition(states: dict[str, str], task_id: str, target: str) -> str:
    current = states[task_id]
    if target not in ALLOWED.get(current, frozenset()):
        raise InvalidTransition(f"task '{task_id}' cannot move from {current} to {target}")
    states[task_id] = target
    return current


def promotable(graph: TaskGraph, states: dict[str, str]) -> list[str]:
    """Pending tasks whose dependencies have all succeeded."""
    return [
        task_id
        for task_id in graph.order
        if states[task_id] == "pending" and all(states[dep] == "succeeded" for dep in graph.tasks[task_id].depends_on)
    ]


def blockable(graph: TaskGraph, states: dict[str, str]) -> list[str]:
    """Pending tasks with at least one dependency that can no longer succeed."""
    return [
        task_id
        for task_id in graph.order
        if states[task_id] == "pending"
        and any(states[dep] in BAD_DEPENDENCY for dep in graph.tasks[task_id].depends_on)
    ]


def dispatchable(graph: TaskGraph, states: dict[str, str]) -> list[str]:
    """Ready tasks (first attempts and scheduled retries) in proposal order."""
    return [task_id for task_id in graph.order if states[task_id] == "ready"]


def is_settled(states: dict[str, str]) -> bool:
    return all(state in TERMINAL for state in states.values())
