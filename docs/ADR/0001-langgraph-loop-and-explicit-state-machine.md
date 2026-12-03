# ADR 0001: LangGraph for the run loop, with an explicit task state machine

Status: accepted (2026-12-03)

## Context

A run alternates between choosing ready tasks, dispatching them in waves, and re-scheduling after each wave,
until nothing is ready or the run stops. The loop must respect a deadline, a tool-call budget and cancellation,
and its decisions must be visible for audit and for replay in the UI.

## Decision

- Use **LangGraph** (`StateGraph`) for the loop with three nodes: `schedule`, `dispatch` and `finish`, and a
  conditional edge from `schedule`. The graph decides *what happens next*.
- Keep **task state** outside the graph in `RunContext`, changed only through `move()`, which validates the
  transition against `graph/scheduler.py` and appends a timeline event. The graph state holds only the next step.
- Run the whole loop under `asyncio.wait_for`. On timeout, the engine settles in-flight work explicitly.

## Alternatives considered

- **A plain `while` loop.** Equally correct and smaller, but it hides the step boundaries that the PRD asks
  to be observable, and it gives no natural place for per-node spans.
- **LangGraph state holding task states.** Would couple the framework's state merge rules to the audit record;
  rejected so that the timeline is written at exactly one point.
- **A durable workflow engine (Temporal, Step Functions).** Right for multi-hour work with durable timers; out of
  scope for this vertical slice, which runs in seconds in one process.

## Consequences

- Each node is a traced span (`schedule`, `dispatch_wave`), which makes the loop legible in the trace view.
- Tests can drive the engine directly (`tests/unit/test_engine.py`) without HTTP or a database.
- The engine depends on LangGraph's async API. Upgrades are pinned by range in `backend/pyproject.toml`.
- Work is not durable across process restarts. A stopped run is reconciled to `unknown_outcome`, not resumed.
  Resumption from a checkpoint is deferred.
