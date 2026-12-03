"""LangGraph execution loop: schedule -> dispatch -> schedule ... -> finish.

The graph only decides *what happens next*. Task state changes happen in the nodes through
RunContext.move(), so the timeline stays an exact record. The whole loop runs under the run
deadline; when the deadline fires, in-flight tasks are settled explicitly (side-effecting
tasks become unknown_outcome, the rest failed) before the summary is computed.
"""

import asyncio
from dataclasses import dataclass
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ..contracts import AttemptView, TaskView
from ..graph import scheduler
from ..telemetry import tasks as task_metric
from ..telemetry import tracer
from ..tools.registry import REGISTRY
from .context import RunContext
from .executor import execute_attempt


class EngineState(TypedDict):
    stop: str


@dataclass(frozen=True)
class RunOutcome:
    status: str
    error_code: str | None


MESSAGES = {
    "UNKNOWN_REMOTE_OUTCOME": "A side-effecting task timed out; its outcome is unknown and was not retried.",
    "DEADLINE_EXCEEDED": "The run deadline was reached before every task settled.",
    "BUDGET_EXHAUSTED": "The tool-call budget was exhausted before every task ran.",
    "RUN_CANCELLED": "The run was cancelled at a scheduling point.",
    "POLICY_DENIED": "A task requires a role the caller does not hold.",
    "RETRIES_EXHAUSTED": "A task failed after its bounded attempts.",
}


def _settle_blocked(ctx: RunContext) -> None:
    while True:
        blocked = scheduler.blockable(ctx.graph, ctx.states)
        if not blocked:
            return
        for task_id in blocked:
            ctx.move(task_id, "blocked", "a dependency cannot succeed")


def _schedule_step(ctx: RunContext) -> str:
    if ctx.cancel_requested:
        for task_id in ctx.non_terminal():
            ctx.move(task_id, "cancelled", "run cancelled")
        ctx.record_audit("engine", "run.cancelled", "cancelled")
        return "finish"
    _settle_blocked(ctx)
    for task_id in scheduler.promotable(ctx.graph, ctx.states):
        ctx.move(task_id, "ready", "dependencies succeeded")
    ready = scheduler.dispatchable(ctx.graph, ctx.states)
    if ready and ctx.budget_remaining <= 0:
        ctx.budget_exhausted = True
        for task_id in ready:
            ctx.move(task_id, "blocked", "tool-call budget exhausted")
        _settle_blocked(ctx)
        ready = []
    return "dispatch" if ready else "finish"


def _build(ctx: RunContext):
    async def schedule(_: EngineState) -> dict:
        with tracer.start_as_current_span("schedule") as span:
            stop = _schedule_step(ctx)
            span.set_attribute("schedule.next", stop)
        return {"stop": stop}

    async def dispatch(_: EngineState) -> dict:
        ready = scheduler.dispatchable(ctx.graph, ctx.states)
        width = min(ctx.limits.max_parallel, ctx.budget_remaining, len(ready))
        wave = ready[:width]
        ctx.wave += 1
        with tracer.start_as_current_span("dispatch_wave") as span:
            span.set_attribute("wave.number", ctx.wave)
            span.set_attribute("wave.size", len(wave))
            await asyncio.gather(*(execute_attempt(ctx, task_id) for task_id in wave))
        if ctx.plan.cancel_after_first_wave and ctx.wave == 1:
            ctx.cancel_requested = True
        return {}

    async def finish(_: EngineState) -> dict:
        return {}

    graph = StateGraph(EngineState)
    graph.add_node("schedule", schedule)
    graph.add_node("dispatch", dispatch)
    graph.add_node("finish", finish)
    graph.add_edge(START, "schedule")
    graph.add_conditional_edges("schedule", lambda state: state["stop"], {"dispatch": "dispatch", "finish": "finish"})
    graph.add_edge("dispatch", "schedule")
    graph.add_edge("finish", END)
    return graph.compile()


def _settle_after_deadline(ctx: RunContext) -> None:
    for task_id in ctx.graph.order:
        state = ctx.states[task_id]
        if state == "running":
            if REGISTRY[ctx.graph.tasks[task_id].tool].SPEC.side_effect == "external":
                ctx.attempts[task_id].append(
                    AttemptView(
                        number=len(ctx.attempts[task_id]) + 1, outcome="unknown_outcome", code="UNKNOWN_REMOTE_OUTCOME"
                    )
                )
                ctx.error_codes[task_id] = "UNKNOWN_REMOTE_OUTCOME"
                ctx.move(task_id, "unknown_outcome", "deadline reached while the remote outcome was pending")
            else:
                ctx.attempts[task_id].append(
                    AttemptView(number=len(ctx.attempts[task_id]) + 1, outcome="deadline", code="DEADLINE_EXCEEDED")
                )
                ctx.error_codes[task_id] = "DEADLINE_EXCEEDED"
                ctx.move(task_id, "failed", "deadline reached")
    for task_id in ctx.non_terminal():
        ctx.move(task_id, "cancelled", "deadline reached before the task started")


def summarize(ctx: RunContext) -> RunOutcome:
    states = list(ctx.states.values())
    if any(state == "unknown_outcome" for state in states):
        return RunOutcome("unknown_outcome", "UNKNOWN_REMOTE_OUTCOME")
    if ctx.deadline_hit:
        return RunOutcome("deadline_exceeded", "DEADLINE_EXCEEDED")
    if ctx.cancel_requested and any(state == "cancelled" for state in states):
        return RunOutcome("cancelled", "RUN_CANCELLED")
    if all(state == "succeeded" for state in states):
        return RunOutcome("succeeded", None)
    first_error = next((ctx.error_codes[task_id] for task_id in ctx.graph.order if task_id in ctx.error_codes), None)
    if first_error is None:
        first_error = "BUDGET_EXHAUSTED" if ctx.budget_exhausted else "DEPENDENCY_BLOCKED"
    return RunOutcome("failed", first_error)


async def run_plan(ctx: RunContext, deadline_seconds: float) -> RunOutcome:
    compiled = _build(ctx)
    try:
        await asyncio.wait_for(compiled.ainvoke({"stop": ""}), timeout=deadline_seconds)
    except TimeoutError:
        ctx.deadline_hit = True
        _settle_after_deadline(ctx)
    for task_id in ctx.graph.order:
        task_metric.labels(state=ctx.states[task_id]).inc()
    return summarize(ctx)


def task_views(ctx: RunContext) -> list[TaskView]:
    views = []
    for task_id in ctx.graph.order:
        spec = ctx.graph.tasks[task_id]
        views.append(
            TaskView(
                id=task_id,
                title=spec.title,
                tool=spec.tool,
                depends_on=list(spec.depends_on),
                layer=ctx.layers[task_id],
                side_effect=REGISTRY[spec.tool].SPEC.side_effect,
                state=ctx.states[task_id],
                attempts=ctx.attempts[task_id],
                output=ctx.outputs.get(task_id),
                error_code=ctx.error_codes.get(task_id),
            )
        )
    return views


def message_for(code: str | None) -> str:
    return MESSAGES.get(code or "", "The run did not complete successfully.")
