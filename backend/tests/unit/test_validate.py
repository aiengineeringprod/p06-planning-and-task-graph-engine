"""Graph validation and layering: valid DAGs, cycles, dangling references, limits and unknown tools."""

from app.contracts import Limits
from app.graph.layers import compute_layers
from app.graph.validate import validate_proposal
from app.tools.registry import REGISTRY
from tests.helpers import proposal, task

TOOLS = REGISTRY.keys()


def codes(report) -> list[str]:
    return [issue.code for issue in report.issues]


def test_diamond_graph_is_valid_with_expected_layers():
    graph = proposal(
        task("root"),
        task("left", depends_on=["root"]),
        task("right", depends_on=["root"]),
        task("join", depends_on=["left", "right"]),
    )
    report = validate_proposal(graph, Limits(), TOOLS)
    assert report.valid
    assert report.layers == [["root"], ["left", "right"], ["join"]]
    assert report.depth == 3
    assert report.edges == 4


def test_two_task_cycle_is_rejected_with_graph_cycle():
    report = validate_proposal(
        proposal(task("draft", depends_on=["verify"]), task("verify", depends_on=["draft"])), Limits(), TOOLS
    )
    assert not report.valid
    assert codes(report) == ["GRAPH_CYCLE"]
    assert report.layers == []


def test_self_dependency_is_a_cycle():
    report = validate_proposal(proposal(task("loop", depends_on=["loop"])), Limits(), TOOLS)
    assert codes(report) == ["GRAPH_CYCLE"]


def test_unknown_dependency_is_graph_invalid():
    report = validate_proposal(proposal(task("verify", depends_on=["missing"])), Limits(), TOOLS)
    assert codes(report) == ["GRAPH_INVALID"]


def test_duplicate_ids_are_graph_invalid():
    report = validate_proposal(proposal(task("same"), task("same")), Limits(), TOOLS)
    assert "GRAPH_INVALID" in codes(report)


def test_unknown_tool_is_refused_deny_by_default():
    report = validate_proposal(proposal(task("shell", tool="shell_exec")), Limits(), TOOLS)
    assert codes(report) == ["UNKNOWN_TOOL"]


def test_task_count_at_limit_is_allowed_and_one_over_is_refused():
    limits = Limits(max_tasks=3)
    at_limit = proposal(task("a1"), task("b1"), task("c1"))
    over = proposal(task("a1"), task("b1"), task("c1"), task("d1"))
    assert validate_proposal(at_limit, limits, TOOLS).valid
    assert codes(validate_proposal(over, limits, TOOLS)) == ["LIMIT_EXCEEDED"]


def test_chain_depth_at_limit_is_allowed_and_one_deeper_is_refused():
    limits = Limits(max_depth=3)
    chain3 = proposal(task("s1"), task("s2", depends_on=["s1"]), task("s3", depends_on=["s2"]))
    chain4 = proposal(*chain3.tasks, task("s4", depends_on=["s3"]))
    assert validate_proposal(chain3, limits, TOOLS).valid
    assert codes(validate_proposal(chain4, limits, TOOLS)) == ["LIMIT_EXCEEDED"]


def test_compute_layers_leaves_cycle_members_over():
    layers, leftover = compute_layers(
        [task("ok"), task("a1", depends_on=["b1"]), task("b1", depends_on=["a1"]), task("c1", depends_on=["ok"])]
    )
    assert layers == [["ok"], ["c1"]]
    assert leftover == {"a1", "b1"}
