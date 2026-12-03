"""Schema boundaries: positive, negative and boundary cases for the request contracts."""

import pytest
from pydantic import ValidationError

from app.contracts import GraphProposal, Limits, RunRequest, TaskSpec
from tests.helpers import task


def run_body(**changes) -> dict:
    body = {
        "tenant_id": "tenant-a",
        "caller_id": "engineer",
        "purpose": "Unit test",
        "goal": "Plan a release",
        "planner": "fixture",
        "template": "release_checklist",
    }
    body.update(changes)
    return body


def test_limits_accept_documented_ceilings_and_reject_one_above():
    Limits(max_tasks=32, max_depth=8, max_attempts=3, max_parallel=8, tool_call_budget=64, deadline_seconds=30)
    with pytest.raises(ValidationError):
        Limits(max_tasks=33)
    with pytest.raises(ValidationError):
        Limits(deadline_seconds=30.5)


def test_limits_reject_zero_and_unknown_fields():
    with pytest.raises(ValidationError):
        Limits(max_attempts=0)
    with pytest.raises(ValidationError):
        Limits(retry_forever=True)


def test_task_id_pattern_accepts_snake_case_and_rejects_others():
    assert TaskSpec(id="ab", title="x", tool="read_inventory").id == "ab"
    for bad in ["A", "1abc", "has-dash", "x" * 41]:
        with pytest.raises(ValidationError):
            TaskSpec(id=bad, title="x", tool="read_inventory")


def test_task_rejects_tenant_or_role_fields_from_model_output():
    with pytest.raises(ValidationError):
        TaskSpec.model_validate({"id": "a1", "title": "x", "tool": "read_inventory", "tenant_id": "other"})
    with pytest.raises(ValidationError):
        GraphProposal.model_validate(
            {"tasks": [{"id": "a1", "title": "x", "tool": "read_inventory", "role": "operator"}]}
        )


def test_title_rejects_control_characters_and_is_trimmed():
    assert task("a1", title="  padded  ").title == "padded"
    with pytest.raises(ValidationError):
        TaskSpec(id="a1", title="line\nbreak", tool="read_inventory")


def test_dependency_list_is_bounded():
    deps = [f"t{i:02d}" for i in range(8)]
    assert len(TaskSpec(id="a1", title="x", tool="read_inventory", depends_on=deps).depends_on) == 8
    with pytest.raises(ValidationError):
        TaskSpec(id="a1", title="x", tool="read_inventory", depends_on=deps + ["t99"])


def test_proposal_requires_at_least_one_and_at_most_32_tasks():
    with pytest.raises(ValidationError):
        GraphProposal(tasks=[])
    with pytest.raises(ValidationError):
        GraphProposal(tasks=[task(f"t{i:02d}") for i in range(33)])


def test_supplied_planner_requires_a_proposal():
    with pytest.raises(ValidationError):
        RunRequest.model_validate(run_body(planner="supplied"))
    assert RunRequest.model_validate(
        run_body(planner="supplied", proposal={"tasks": [{"id": "a1", "title": "x", "tool": "read_inventory"}]})
    )


def test_request_rejects_unknown_scenario_and_bad_correlation_id():
    with pytest.raises(ValidationError):
        RunRequest.model_validate(run_body(scenario="drop_tables"))
    with pytest.raises(ValidationError):
        RunRequest.model_validate(run_body(correlation_id="has spaces"))


def test_fingerprint_is_stable_and_changes_with_payload():
    first = RunRequest.model_validate(run_body())
    same = RunRequest.model_validate(run_body())
    other = RunRequest.model_validate(run_body(goal="Plan a different release"))
    assert first.fingerprint() == same.fingerprint()
    assert first.fingerprint() != other.fingerprint()
