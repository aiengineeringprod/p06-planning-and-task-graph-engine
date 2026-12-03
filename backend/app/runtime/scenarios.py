"""Replayable fault-injection scenarios. Deterministic: the same scenario always gives the same run.

Each scenario maps a task id to the outcome of each successive attempt. Attempts beyond the
list succeed. `delay_ms` overrides a tool's simulated duration, used to exercise the deadline.
"""

from dataclasses import dataclass, field

from ..contracts import Scenario


@dataclass(frozen=True)
class ScenarioPlan:
    outcomes: dict[str, tuple[str, ...]] = field(default_factory=dict)
    delay_ms: dict[str, int] = field(default_factory=dict)
    cancel_after_first_wave: bool = False


SCENARIOS: dict[str, ScenarioPlan] = {
    "none": ScenarioPlan(),
    "transient_failure": ScenarioPlan(outcomes={"verify": ("transient",)}),
    "timeout_then_retry": ScenarioPlan(outcomes={"draft": ("timeout",)}),
    "retries_exhausted": ScenarioPlan(outcomes={"verify": ("transient", "transient", "transient")}),
    "unknown_outcome": ScenarioPlan(outcomes={"notify": ("timeout",)}),
    "cancel_after_wave": ScenarioPlan(cancel_after_first_wave=True),
    "slow_verification": ScenarioPlan(delay_ms={"verify": 2500}),
    "cyclic_proposal": ScenarioPlan(),
    "unknown_tool": ScenarioPlan(),
}


def plan_for(scenario: Scenario | str) -> ScenarioPlan:
    try:
        return SCENARIOS[scenario]
    except KeyError as exc:
        raise ValueError(f"unknown scenario {scenario!r}") from exc


def outcome_for(plan: ScenarioPlan, task_id: str, attempt: int) -> str:
    sequence = plan.outcomes.get(task_id, ())
    return sequence[attempt - 1] if attempt - 1 < len(sequence) else "ok"
