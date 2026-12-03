"""Least-privilege gate and deterministic fault scenarios."""

import pytest

from app.runtime.policy import authorize_tool
from app.runtime.scenarios import SCENARIOS, outcome_for, plan_for


def test_engineer_may_run_read_only_and_internal_tools():
    for tool in ["read_inventory", "draft_summary", "verify_checks"]:
        assert authorize_tool("engineer", tool).allowed


def test_engineer_is_denied_the_operator_only_external_tool():
    decision = authorize_tool("engineer", "publish_notice")
    assert not decision.allowed
    assert decision.code == "POLICY_DENIED"


def test_operator_may_run_every_registered_tool():
    assert authorize_tool("operator", "publish_notice").allowed


def test_unregistered_tool_is_denied_by_default_for_every_role():
    for role in ["engineer", "operator"]:
        decision = authorize_tool(role, "shell_exec")
        assert not decision.allowed and decision.code == "UNKNOWN_TOOL"


def test_unknown_role_gets_no_privilege():
    assert not authorize_tool("root", "read_inventory").allowed


def test_scenario_outcomes_follow_attempt_order_then_succeed():
    plan = plan_for("transient_failure")
    assert outcome_for(plan, "verify", 1) == "transient"
    assert outcome_for(plan, "verify", 2) == "ok"
    assert outcome_for(plan, "unrelated", 1) == "ok"


def test_retries_exhausted_scenario_fails_three_attempts():
    plan = plan_for("retries_exhausted")
    assert [outcome_for(plan, "verify", n) for n in (1, 2, 3)] == ["transient"] * 3


def test_unknown_scenario_is_refused():
    with pytest.raises(ValueError):
        plan_for("drop_everything")


def test_every_scenario_name_resolves():
    for name in SCENARIOS:
        assert plan_for(name) is SCENARIOS[name]
