"""State machine and ready-set rules. Illegal moves must raise, never silently succeed."""

import pytest

from app.graph.model import TaskGraph
from app.graph.scheduler import (
    InvalidTransition,
    blockable,
    dispatchable,
    is_settled,
    promotable,
    transition,
)
from tests.helpers import task


def graph_and_states():
    tasks = [task("root"), task("mid", depends_on=["root"]), task("leaf", depends_on=["mid"])]
    graph = TaskGraph.from_tasks(tasks)
    return graph, {task_id: "pending" for task_id in graph.order}


def test_only_tasks_with_all_dependencies_succeeded_are_promotable():
    graph, states = graph_and_states()
    assert promotable(graph, states) == ["root"]
    states["root"] = "succeeded"
    assert promotable(graph, states) == ["mid"]


def test_failed_dependency_blocks_the_whole_downstream_chain_after_settling():
    graph, states = graph_and_states()
    states["root"] = "failed"
    assert blockable(graph, states) == ["mid"]
    transition(states, "mid", "blocked")
    assert blockable(graph, states) == ["leaf"]


def test_dispatchable_lists_ready_tasks_in_proposal_order():
    graph, states = graph_and_states()
    states["root"] = "ready"
    states["mid"] = "ready"
    assert dispatchable(graph, states) == ["root", "mid"]


def test_legal_path_pending_ready_running_succeeded():
    states = {"t": "pending"}
    for target in ["ready", "running", "succeeded"]:
        transition(states, "t", target)
    assert states["t"] == "succeeded"


def test_retry_path_running_back_to_ready_is_legal():
    states = {"t": "running"}
    transition(states, "t", "ready")
    assert states["t"] == "ready"


@pytest.mark.parametrize(
    ("current", "target"),
    [
        ("succeeded", "running"),
        ("failed", "ready"),
        ("pending", "succeeded"),
        ("denied", "running"),
        ("cancelled", "ready"),
    ],
)
def test_terminal_and_skipping_moves_are_refused(current, target):
    states = {"t": current}
    with pytest.raises(InvalidTransition):
        transition(states, "t", target)
    assert states["t"] == current


def test_is_settled_only_when_every_task_is_terminal():
    assert is_settled({"a": "succeeded", "b": "cancelled"})
    assert not is_settled({"a": "succeeded", "b": "ready"})
