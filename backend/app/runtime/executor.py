"""Runs one attempt of one task. The policy gate is evaluated here, at the enforcement point.

Outcome handling:
- ok: the tool runs and the task succeeds.
- transient / timeout on an internal or read-only tool: bounded retry with exponential backoff.
- timeout on an external (side-effecting) tool: unknown_outcome. The call may have happened,
  so it is never retried automatically and dependants are blocked.
"""

import asyncio
from time import perf_counter

from ..contracts import AttemptView
from ..telemetry import attempts as attempt_metric
from ..telemetry import policy_denials, retries, tracer
from ..tools.registry import REGISTRY
from .context import RunContext
from .policy import authorize_tool
from .scenarios import outcome_for


async def execute_attempt(ctx: RunContext, task_id: str) -> None:
    spec = ctx.graph.tasks[task_id]
    module = REGISTRY[spec.tool]
    number = len(ctx.attempts[task_id]) + 1

    with tracer.start_as_current_span("policy_check") as span:
        span.set_attribute("task.id", task_id)
        span.set_attribute("tool.name", spec.tool)
        decision = authorize_tool(ctx.role, spec.tool)
        span.set_attribute("policy.allowed", decision.allowed)
    if not decision.allowed:
        ctx.policy_denials += 1
        policy_denials.labels(code=decision.code or "UNKNOWN").inc()
        ctx.attempts[task_id].append(AttemptView(number=number, outcome="denied", code=decision.code))
        ctx.error_codes[task_id] = decision.code or "POLICY_DENIED"
        ctx.move(task_id, "denied", f"{decision.code}: {decision.reason}")
        ctx.record_audit("policy", f"tool.authorize:{spec.tool}", f"denied:{decision.code}")
        return

    ctx.budget_remaining -= 1
    ctx.tool_calls += 1
    ctx.move(task_id, "running", f"attempt {number} of {ctx.limits.max_attempts}")
    outcome = outcome_for(ctx.plan, task_id, number)
    duration_ms = ctx.plan.delay_ms.get(task_id, module.SPEC.duration_ms)
    started = perf_counter()

    with tracer.start_as_current_span("execute_task") as span:
        span.set_attribute("task.id", task_id)
        span.set_attribute("task.attempt", number)
        span.set_attribute("tool.name", spec.tool)
        span.set_attribute("tool.outcome", outcome)
        await asyncio.sleep(duration_ms / 1000)

        if outcome == "ok":
            output = await module.run(spec.title)
            ctx.outputs[task_id] = output
            elapsed = (perf_counter() - started) * 1000
            ctx.attempts[task_id].append(AttemptView(number=number, outcome="succeeded", duration_ms=round(elapsed, 2)))
            attempt_metric.labels(outcome="succeeded").inc()
            ctx.move(task_id, "succeeded", "tool completed")
            ctx.record_audit("engine", f"task.complete:{task_id}", "succeeded")
            return

        if outcome == "timeout" and module.SPEC.side_effect == "external":
            ctx.attempts[task_id].append(
                AttemptView(
                    number=number, outcome="unknown_outcome", code="UNKNOWN_REMOTE_OUTCOME", duration_ms=duration_ms
                )
            )
            ctx.error_codes[task_id] = "UNKNOWN_REMOTE_OUTCOME"
            attempt_metric.labels(outcome="unknown_outcome").inc()
            ctx.move(task_id, "unknown_outcome", "timed out after a side effect; not retried")
            ctx.record_audit("engine", f"task.complete:{task_id}", "unknown_outcome")
            span.set_attribute("task.unknown_outcome", True)
            return

        code = "TIMEOUT" if outcome == "timeout" else "TRANSIENT_FAILURE"
        attempt_outcome = "timeout" if outcome == "timeout" else "transient"
        attempt_metric.labels(outcome=attempt_outcome).inc()
        if number < ctx.limits.max_attempts:
            backoff = min(ctx.backoff_cap, ctx.backoff_base * (2 ** (number - 1)))
            backoff_ms = int(backoff * 1000)
            ctx.attempts[task_id].append(
                AttemptView(
                    number=number, outcome=attempt_outcome, code=code, backoff_ms=backoff_ms, duration_ms=duration_ms
                )
            )
            retries.labels(code=code).inc()
            ctx.move(task_id, "ready", f"{code}: retry after {backoff_ms} ms")
            await asyncio.sleep(backoff)
            return

        ctx.attempts[task_id].append(
            AttemptView(number=number, outcome=attempt_outcome, code=code, duration_ms=duration_ms)
        )
        ctx.error_codes[task_id] = "RETRIES_EXHAUSTED"
        ctx.move(task_id, "failed", f"{code}: attempts exhausted")
        ctx.record_audit("engine", f"task.complete:{task_id}", "failed")
