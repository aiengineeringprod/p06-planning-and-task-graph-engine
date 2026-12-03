"""LangGraph execution: success, bounded retry, timeout, unknown outcome, budget, cancel, deadline."""

import pytest

from app.contracts import Limits
from app.planners import fixture
from app.runtime.context import RunContext
from app.runtime.engine import run_plan, task_views
from app.runtime.scenarios import plan_for


def make_ctx(template="release_checklist", scenario="none", role="engineer", **limit_changes):
    proposal = fixture.propose(template, scenario)
    limits = Limits(**limit_changes)
    return RunContext.create(
        run_id="run-test",
        role=role,
        proposal=proposal,
        limits=limits,
        plan=plan_for(scenario),
        scenario=scenario,
        backoff_base=0.0,
        backoff_cap=0.0,
    )


def states(ctx) -> dict[str, str]:
    return {view.id: view.state for view in task_views(ctx)}


async def test_clean_run_succeeds_every_task_once():
    ctx = make_ctx()
    outcome = await run_plan(ctx, deadline_seconds=5)
    assert outcome.status == "succeeded" and outcome.error_code is None
    assert set(states(ctx).values()) == {"succeeded"}
    assert ctx.tool_calls == 5


async def test_transient_failure_is_retried_once_and_then_succeeds():
    ctx = make_ctx(scenario="transient_failure")
    outcome = await run_plan(ctx, deadline_seconds=5)
    assert outcome.status == "succeeded"
    verify = next(view for view in task_views(ctx) if view.id == "verify")
    assert [attempt.outcome for attempt in verify.attempts] == ["transient", "succeeded"]
    assert ctx.tool_calls == 6
    assert any(event.to_state == "ready" and "retry" in event.note for event in ctx.timeline)


async def test_timeout_on_internal_tool_is_retried():
    ctx = make_ctx(scenario="timeout_then_retry")
    outcome = await run_plan(ctx, deadline_seconds=5)
    assert outcome.status == "succeeded"
    draft = next(view for view in task_views(ctx) if view.id == "draft")
    assert draft.attempts[0].outcome == "timeout"


async def test_retries_are_bounded_by_max_attempts():
    ctx = make_ctx(scenario="retries_exhausted", max_attempts=2)
    outcome = await run_plan(ctx, deadline_seconds=5)
    assert outcome.status == "failed" and outcome.error_code == "RETRIES_EXHAUSTED"
    assert states(ctx)["verify"] == "failed"
    assert states(ctx)["summary"] == "blocked"
    verify = next(view for view in task_views(ctx) if view.id == "verify")
    assert len(verify.attempts) == 2


async def test_side_effect_timeout_is_unknown_outcome_and_never_retried():
    ctx = make_ctx(template="incident_triage", scenario="unknown_outcome", role="operator")
    outcome = await run_plan(ctx, deadline_seconds=5)
    assert outcome.status == "unknown_outcome" and outcome.error_code == "UNKNOWN_REMOTE_OUTCOME"
    notify = next(view for view in task_views(ctx) if view.id == "notify")
    assert [attempt.outcome for attempt in notify.attempts] == ["unknown_outcome"]
    assert states(ctx)["notify"] == "unknown_outcome"


async def test_policy_denial_stops_only_the_dependants_of_the_denied_task():
    ctx = make_ctx(template="incident_triage", role="engineer")
    outcome = await run_plan(ctx, deadline_seconds=5)
    assert outcome.status == "failed" and outcome.error_code == "POLICY_DENIED"
    assert states(ctx)["notify"] == "denied"
    assert ctx.policy_denials == 1
    assert ctx.tool_calls == 3  # the denied step never consumed budget


async def test_tool_call_budget_is_enforced_before_it_is_exceeded():
    ctx = make_ctx(tool_call_budget=2)
    outcome = await run_plan(ctx, deadline_seconds=5)
    assert outcome.status == "failed" and outcome.error_code == "BUDGET_EXHAUSTED"
    assert ctx.tool_calls == 2
    assert "blocked" in set(states(ctx).values())


async def test_cancel_after_first_wave_cancels_all_remaining_tasks():
    ctx = make_ctx(scenario="cancel_after_wave")
    outcome = await run_plan(ctx, deadline_seconds=5)
    assert outcome.status == "cancelled" and outcome.error_code == "RUN_CANCELLED"
    assert states(ctx)["inventory"] == "succeeded"
    assert {state for name, state in states(ctx).items() if name != "inventory"} == {"cancelled"}


async def test_deadline_settles_in_flight_work_and_reports_deadline_exceeded():
    ctx = make_ctx(scenario="slow_verification")
    outcome = await run_plan(ctx, deadline_seconds=0.6)
    assert outcome.status == "deadline_exceeded" and outcome.error_code == "DEADLINE_EXCEEDED"
    assert states(ctx)["verify"] == "failed"
    assert states(ctx)["summary"] == "cancelled"
    verify = next(view for view in task_views(ctx) if view.id == "verify")
    assert verify.attempts[-1].outcome == "deadline"


async def test_timeline_steps_are_contiguous_and_every_move_is_recorded():
    ctx = make_ctx()
    await run_plan(ctx, deadline_seconds=5)
    steps = [event.step for event in ctx.timeline]
    assert steps == list(range(1, len(steps) + 1))
    assert all(event.from_state is not None for event in ctx.timeline)


@pytest.mark.parametrize("template", ["release_checklist", "data_pipeline", "incident_triage"])
async def test_every_fixture_template_runs_to_a_terminal_status_for_operators(template):
    ctx = make_ctx(template=template, role="operator")
    outcome = await run_plan(ctx, deadline_seconds=5)
    assert outcome.status == "succeeded"
