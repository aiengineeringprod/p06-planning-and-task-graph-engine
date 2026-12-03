"""Mutable state of one run: task states, attempts, budget and the replayable timeline.

Only the engine and executor change it, and only through move() so every transition is logged.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from ..contracts import AttemptView, AuditEvent, GraphProposal, Limits, TimelineEvent
from ..graph import scheduler
from ..graph.layers import layer_of
from ..graph.model import TaskGraph
from .scenarios import ScenarioPlan


@dataclass
class RunContext:
    run_id: str
    role: str
    graph: TaskGraph
    layers: dict[str, int]
    limits: Limits
    plan: ScenarioPlan
    scenario: str
    backoff_base: float
    backoff_cap: float
    states: dict[str, str] = field(default_factory=dict)
    attempts: dict[str, list[AttemptView]] = field(default_factory=dict)
    outputs: dict[str, str] = field(default_factory=dict)
    error_codes: dict[str, str] = field(default_factory=dict)
    timeline: list[TimelineEvent] = field(default_factory=list)
    audit: list[AuditEvent] = field(default_factory=list)
    budget_remaining: int = 0
    tool_calls: int = 0
    policy_denials: int = 0
    step: int = 0
    wave: int = 0
    cancel_requested: bool = False
    deadline_hit: bool = False
    budget_exhausted: bool = False

    @classmethod
    def create(
        cls,
        *,
        run_id: str,
        role: str,
        proposal: GraphProposal,
        limits: Limits,
        plan: ScenarioPlan,
        scenario: str,
        backoff_base: float,
        backoff_cap: float,
    ) -> "RunContext":
        graph = TaskGraph.from_tasks(proposal.tasks)
        return cls(
            run_id=run_id,
            role=role,
            graph=graph,
            layers=layer_of(proposal.tasks),
            limits=limits,
            plan=plan,
            scenario=scenario,
            backoff_base=backoff_base,
            backoff_cap=backoff_cap,
            states={task_id: "pending" for task_id in graph.order},
            attempts={task_id: [] for task_id in graph.order},
            budget_remaining=limits.tool_call_budget,
        )

    def move(self, task_id: str, target: str, note: str = "") -> None:
        before = scheduler.transition(self.states, task_id, target)
        self.step += 1
        self.timeline.append(
            TimelineEvent(step=self.step, task_id=task_id, from_state=before, to_state=target, note=note)
        )

    def record_audit(self, actor: str, action: str, outcome: str) -> None:
        self.audit.append(AuditEvent(at=datetime.now(UTC), actor=actor, action=action, outcome=outcome))

    def non_terminal(self) -> list[str]:
        return [task_id for task_id in self.graph.order if self.states[task_id] not in scheduler.TERMINAL]
