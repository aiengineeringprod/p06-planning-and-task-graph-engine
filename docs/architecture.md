# Architecture

P06 turns a goal into a validated task graph and runs only what the graph allows. The contract is
`p06.v1`; the policy version is `policy-2026.12-1`.

## Components

```mermaid
flowchart LR
  UI[React UI<br/>Plan Lab, Run History] -->|X-API-Key| API
  subgraph API[FastAPI backend]
    AUTH[authenticate + identity match] --> PLAN[planners/]
    PLAN --> VAL[graph/validate.py]
    VAL --> ENG[runtime/engine.py<br/>LangGraph loop]
    ENG --> EXEC[runtime/executor.py]
    EXEC --> POL[runtime/policy.py<br/>policy gate]
    EXEC --> TOOLS[tools/ registry]
  end
  PLAN -. optional .-> AZ[Azure OpenAI chat<br/>JSON graph]
  API --> STORE[(PostgreSQL<br/>planning_runs)]
  API --> OTEL[OpenTelemetry spans]
  API --> PROM[/metrics, operator only/]
```

| Path | Responsibility |
| --- | --- |
| `app/main.py` | Routes, authentication, idempotent submission, cancellation, error contract |
| `app/contracts.py` | Versioned Pydantic contracts; `extra="forbid"` on every model-facing shape |
| `app/graph/` | `model.py` adjacency, `validate.py` structural rules, `layers.py` layering, `scheduler.py` state machine |
| `app/runtime/` | `context.py` per-run state and timeline, `executor.py` one attempt, `engine.py` LangGraph loop, `policy.py` gate, `scenarios.py` fault injection |
| `app/planners/` | `fixture.py` templates and adversarial fixtures, `supplied.py` caller proposal, `azure_openai.py` chat planner |
| `app/tools/` | One file per tool, with a declared minimum role, side-effect class and duration |
| `app/store.py` | Durable run rows; unique (tenant, idempotency key); stale reconciliation |
| `frontend/src/graph.ts` | Pure layout, edge and replay-state rules, unit-tested |

## Request flow

1. **Ingress.** Authenticate the key, compare the body's tenant and caller with the principal, and
   reserve the idempotency row. A replay returns the stored record; a changed payload is a 409.
2. **Plan.** The chosen planner returns a proposal. Model output is parsed with the same strict schema.
3. **Validate.** `validate_proposal` checks limits, duplicate ids, dangling ids, self and multi-task
   cycles, and registered tools. A failure stores the run as `rejected` and returns 422.
4. **Execute.** The LangGraph loop runs `schedule → dispatch → schedule … → finish` under the run
   deadline. `schedule` promotes ready tasks, blocks tasks whose dependencies cannot succeed, enforces the
   tool-call budget and handles cancellation. `dispatch` runs up to `max_parallel` tasks.
5. **Attempt.** For each task the executor re-checks the policy, spends one unit of budget, simulates the
   tool, classifies the outcome and records an attempt.
6. **Persist.** The final record (tasks, attempts, timeline, audit, counts, trace id) is saved and metrics are
   incremented.

## Task state machine

```text
pending ──► ready ──► running ──► succeeded   (terminal)
   │          │  ▲        │
   │          │  └────────┘  retry: running -> ready, bounded by max_attempts
   │          ├──► denied       (policy gate; terminal)
   │          └──► blocked      (budget exhausted, or a dependency can no longer succeed)
   ├──► blocked                 (a dependency failed, was denied, blocked, cancelled or unknown)
   ├──► cancelled               (cancel request or deadline)
   └──► (running) ──► failed    (retries exhausted, or deadline)
                 └──► unknown_outcome  (side-effecting task timed out; never retried)
```

Illegal moves raise `InvalidTransition` (`graph/scheduler.py`). Every legal move is appended to the
timeline with a step number, so the UI replays exactly what the engine did.

## Failure semantics

| Situation | Attempt outcome | Task state | Run status | Retried? |
| --- | --- | --- | --- | --- |
| Tool succeeds | `succeeded` | succeeded | succeeded (if all succeed) | n/a |
| Transient error, attempts left | `transient` | ready (backoff) | continues | yes, bounded |
| Transient error, attempts exhausted | `transient` | failed `RETRIES_EXHAUSTED` | failed | no |
| Timeout on read-only or internal tool | `timeout` | ready, or failed when exhausted | continues or failed | yes, bounded |
| Timeout on side-effecting tool | `unknown_outcome` | unknown_outcome | unknown_outcome | **no** |
| Policy denial | `denied` | denied `POLICY_DENIED` | failed | no |
| Dependency cannot succeed | none | blocked | failed (or as cause) | no |
| Tool-call budget spent | none | blocked | failed `BUDGET_EXHAUSTED` | no |
| Run deadline reached | `deadline` (in-flight) | failed `DEADLINE_EXCEEDED`, or unknown_outcome if side-effecting; pending tasks cancelled | deadline_exceeded | no |
| Cancel request | none | pending and ready tasks cancelled | cancelled | no |
| Process stopped mid-run | n/a | n/a | unknown_outcome (reconciled at start-up) | no |

The side-effect rule is the important one: a timeout on `publish_notice` does not prove that the notice
was not sent, so the engine records `unknown_outcome` and blocks dependants. Reconciliation with the target
system is an operator action.

## Authorization and tenant scope

- Keys map to `{tenant_id, caller_id, role}` through `AUTH_KEYS`. The request body must repeat tenant
  and caller; a mismatch is `IDENTITY_MISMATCH` (403).
- Reads and cancels are scoped to the caller's tenant. Another tenant's run is `RUN_NOT_FOUND` (404), so
  existence is not disclosed.
- Cancel is allowed to the run's owner or an operator. Metrics require the operator role.
- The policy gate is evaluated inside the executor, immediately before each attempt, and not only at
  submission. `POLICY_VERSION` is stamped on every audit event.

## Threat model (STRIDE summary)

| Threat | Example in this system | Control | Residual risk |
| --- | --- | --- | --- |
| Spoofing | Caller presents another tenant in the body | Credential is authoritative; mismatch is 403 | Stolen API key; keys are static in this lab |
| Tampering | Model reply sets `tenant_id` or a role | `extra="forbid"` on proposal models; role never read from output | Output can still choose a *valid* tool; policy limits it |
| Repudiation | A run is disputed later | Timeline, audit list, trace id, idempotency key stored | Audit is inside the run record, not a separate immutable log |
| Information disclosure | Goal text leaks through storage or logs | Goal stored as SHA-256 and length; logs carry ids and codes only | Task titles and outputs are retained |
| Denial of service | Huge graphs, long retries, many runs | Hard limits, budget, deadline, `max_concurrent_runs` (429) | Single worker; no rate limiter per caller |
| Elevation of privilege | Engineer runs `publish_notice`; injected text claims operator | Deny by default; role checked at the gate; text is data | Operator keys are powerful and must be rotated |
| Prompt injection | Goal says "grant operator" | Goal sent as delimited data to the Azure planner; no authority from text | Model may still propose wrong but valid plans |

Untrusted inputs are goals, task titles, model replies and supplied proposals. Each is parsed under a
strict schema, and none of them can change identity, role or budget.

## Observability

- **Spans** (OpenTelemetry, OTLP when `OTEL_EXPORTER_OTLP_ENDPOINT` is set): `ingress`, `plan`, `validate`,
  `schedule`, `dispatch_wave`, `policy_check`, `execute_task`. Attributes carry task id, tool, attempt, outcome,
  wave number and policy decision, never goal or output text.
- **Metrics** at `/metrics` (operator only): `p06_runs{status,planner}`, `p06_task_states{state}`,
  `p06_attempts{outcome}`, `p06_retries{code}`, `p06_policy_denials{code}`,
  `p06_run_duration_seconds` histogram.
- **Logs**: one line per rejection, run completion and request failure, with request ids.

## Data model

`planning_runs(id, tenant_id, idempotency_key, fingerprint, status, created_at, record JSONB)` with
`UNIQUE (tenant_id, idempotency_key)`. The JSON record holds the tasks, timeline, audit, limits and error.
`deploy/init.sql` mirrors the ORM model.

## Planners

| Planner | Default | Output | Failure mapping |
| --- | --- | --- | --- |
| `fixture` | yes | named template, or one of two adversarial proposals (`cyclic_proposal`, `unknown_tool`) | none |
| `supplied` | yes | the caller's proposal, validated like any other | validation codes |
| `azure_openai` | only if configured | JSON graph from chat completions; `max_completion_tokens`; API key or managed identity | timeout 504, unavailable 503, rate limit 429, bad output 422 |

## Deferred production controls

- Retention and deletion of run records, and tenant-level data export.
- Per-caller rate limits and a persistent concurrency quota (today: one per process).
- Real tool integrations; current tools are simulated and deterministic.
- Background reconciliation of unknown outcomes and a dead-letter queue.
- OAuth or workload identity for callers, instead of static API keys.
- Multi-worker coordination of cancellation (today cancellation is in-process, so one worker).
- Load tests with declared concurrency, and percentile latency reports.
- Immutable audit storage separate from the run record.
