# Verification

## Current isolated fixture Compose release

The 2026-12-05 working-tree campaign passed **89 backend, 27 frontend and 1
browser test**, with zero skipped tests. Images built successfully; the
Compose-served UI passed readiness, 13-path OpenAPI and Swagger smoke checks.
The browser completed the transient-failure plan, verified engineer refusal
at the operator-only publication tool, rejected a cycle before execution,
visited learning/API pages and graded all seven quiz answers.
Five current captures are persisted in `docs/screenshots/` and linked from the README.

[Machine-readable report](../../../quality/ci-checks/p06-browser-release/results.json)
and redacted sibling logs record the commands and cleanup.
Source SHA-256: `3f850650cfca0bae59847785637c2ba8ad5efcc94a40d4ce9bb9e3dfe808d672`.
Owned namespace: `ci-p06-abc159ba8287`; cleanup passed.

Run `python3 .github/scripts/compose_ci.py --project-id p06 --browser` from the
project root. The standalone runner selects a learning-lab engineer credential
instead of the canonical operator alias, preserving the permission-denial scenario.
Credentials come from a temporary example-based configuration, never the real `.env`.
Existing databases and volumes were not changed.
Live Azure, hosted Actions, clean-checkout reproduction, collector query,
load/latency, mobile layout and independent acceptance remain unverified.

## Historical native verification

The remaining sections describe the original native run, not the current campaign.

Date: 2026-12-03. Contract `p06.v1`. Everything below was run in this workspace unless marked otherwise.

## Environment actually used

| Item | Value |
| --- | --- |
| Docker | `docker info` did not respond (timeout 15 s, exit 1). Docker Desktop was **not** restarted again. **Compose was not run.** |
| PostgreSQL | Own native PostgreSQL 17 cluster on `127.0.0.1:55617`, TCP only, created for this run. Databases `p06` (app) and `p06_test` (tests). The pre-existing server on 55432 was not used. |
| Python | 3.11 virtualenv outside the project tree, installed from the ranges in `backend/pyproject.toml` |
| Node | v26 with the project's locked dependencies |
| Browser | Playwright 1.65 Chromium, headless |
| API | `uvicorn app.main:app` on `127.0.0.1:8006`, `MODEL_PROVIDER=fixture` |
| UI | `vite build` then `vite preview` on `127.0.0.1:5206`, proxying `/api` to 8006 |

## Results

| Check | Command | Result |
| --- | --- | --- |
| Backend unit tests | `pytest tests/unit` | **68 passed** |
| Backend API and durability | `TEST_DATABASE_URL=…p06_test pytest tests/test_api.py` | **21 passed** |
| Backend lint | `ruff check app tests` | clean |
| Frontend typecheck | `tsc --noEmit` | clean |
| Frontend unit tests | `vitest run` | **27 passed** (3 files) |
| Frontend production build | `tsc && vite build` | succeeded |
| Browser end-to-end and screenshots | `playwright test` | **1 passed**; 5 screenshots |
| OpenAPI export | `GET /openapi.json` to `api/openapi.json` | 14 operations, all with summaries |
| Compose file structure | parsed as YAML | services `db, api, ui, tracing, ui-tests, tests, test-db` |
| Wheel contents | `pip wheel .` | includes `app/data/templates.json` |

## Acceptance criteria (PRD section 12)

| # | Criterion | Evidence | Status |
| --- | --- | --- | --- |
| 1 | Setup and execution work from a clean checkout using documented commands | Native path in README run on a freshly created database and cluster; all 89 backend tests and the UI e2e passed. **Compose path not run** (Docker unresponsive). | Partially verified |
| 2 | API contracts and configuration are versioned | `contract_version: p06.v1` and `policy_version` on every run (`test_api.py::test_clean_run_succeeds_and_stores_no_goal_text`); `Limits` and `Settings` bounds; `api/openapi.json` export; `GET /api/v1/taxonomy` | Verified |
| 3 | At least 10 positive, negative and boundary test cases | 68 unit tests. Boundaries: `test_contracts.py::test_limits_accept_documented_ceilings_and_reject_one_above`, `test_validate.py::test_task_count_at_limit_is_allowed_and_one_over_is_refused`, `test_validate.py::test_chain_depth_at_limit_is_allowed_and_one_deeper_is_refused`, `test_contracts.py::test_dependency_list_is_bounded`, `test_contracts.py::test_proposal_requires_at_least_one_and_at_most_32_tasks`. Negative: `test_scheduler.py::test_terminal_and_skipping_moves_are_refused` (5 cases), `test_validate.py` cycle, duplicate, dangling and unknown-tool cases | Verified |
| 4 | Authorization and tenant isolation tests pass | `test_api.py::test_requests_without_a_valid_key_are_refused`, `test_body_identity_must_match_the_credential`, `test_engineer_run_of_operator_tool_is_denied_least_privilege`, `test_other_tenants_cannot_read_or_cancel_a_run`, `test_metrics_are_operator_only`; `test_policy_and_scenarios.py` (deny by default, role ranks) | Verified |
| 5 | Timeout, retry and unknown-outcome behaviour demonstrated | `test_engine.py::test_transient_failure_is_retried_once_and_then_succeeds`, `test_timeout_on_internal_tool_is_retried`, `test_retries_are_bounded_by_max_attempts`, `test_side_effect_timeout_is_unknown_outcome_and_never_retried`, `test_deadline_settles_in_flight_work_and_reports_deadline_exceeded`, `test_tool_call_budget_is_enforced_before_it_is_exceeded`; the captured Plan Lab screenshot shows the `verify` task with two attempts after an injected transient failure (the spec itself asserts success, not the attempt count) | Verified |
| 6 | Traces and operational metrics are queryable | `test_api.py::test_metrics_are_operator_only` asserts `p06_runs` is exposed to operators. Spans are created (`ingress`, `plan`, `validate`, `schedule`, `dispatch_wave`, `policy_check`, `execute_task`) but **no OTLP collector was run**, so trace query is not verified. Jaeger is defined in Compose, which was not run. | Partially verified |
| 7 | README includes architecture, local run, test, security and troubleshooting | README sections (checked by inspection) | Verified by inspection |
| 8 | Known limitations and deferred production controls documented | README "Known limitations"; `docs/architecture.md` "Deferred production controls" | Verified by inspection |

## Functional requirements (PRD section 5)

| Requirement | Test or evidence |
| --- | --- |
| 1. Validated request with tenant, caller, purpose, correlation | `test_contracts.py::test_fingerprint_is_stable_and_changes_with_payload`; `test_api.py::test_body_identity_must_match_the_credential` |
| 2. Versioned contracts | AC 2 above |
| 3. Validate all model or external proposals | `test_planners.py::test_azure_planner_refuses_extra_fields_smuggled_into_the_reply`, `test_adversarial_fixtures_are_rejected_by_the_validator`, `test_api.py::test_unknown_tool_in_a_supplied_graph_is_rejected_with_422` |
| 4. Deadlines, budgets, retry limits, cancellation | `test_engine.py::test_deadline_settles_in_flight_work_and_reports_deadline_exceeded`, `test_tool_call_budget_is_enforced_before_it_is_exceeded`, `test_retries_are_bounded_by_max_attempts`, `test_api.py::test_cancel_of_an_active_run_settles_remaining_tasks` |
| 5. Durable state for idempotency, recovery, audit | `test_api.py::test_same_key_and_payload_replays_the_stored_record_with_200`, `test_same_key_with_different_payload_is_a_conflict`, `test_run_records_survive_a_restart_and_stale_rows_become_unknown` |
| 6. Structured result with evidence and error codes | `test_api.py::test_engineer_run_of_operator_tool_is_denied_least_privilege` (error code, policy count); taxonomy endpoint |
| 7. Health, readiness and metrics | `test_api.py::test_health_ready_checks_the_database`; metrics test |
| 8. Deterministic fixtures and replayable scenarios | `runtime/scenarios.py` is a fixed table with no randomness; `test_engine.py` runs the scenarios; `test_policy_and_scenarios.py` checks attempt order |

## Adversarial tests (PRD section 11)

- Injected instruction text in a goal and in a task title: `test_adversarial.py` (2 tests). The title is data;
  the operator tool is still denied to an engineer.
- Identity smuggled in a proposal or model reply: `test_adversarial.py::test_tenant_or_role_in_a_proposal_cannot_reach_the_engine`,
  `test_planners.py::test_azure_planner_refuses_extra_fields_smuggled_into_the_reply`.
- Unregistered tool: `test_adversarial.py::test_unregistered_tool_in_supplied_graph_fails_before_any_scheduling`.
- Prompt-injection framing for the model: `test_planners.py::test_azure_planner_sends_goal_as_delimited_data_not_as_system_text`.
- Cross-tenant access: `test_api.py::test_other_tenants_cannot_read_or_cancel_a_run`.

Not covered: fuzzing, a published injection corpus, and red-team review.

## Failure-injection and evaluation

- Injected faults come from the fixed scenario table (`transient_failure`, `timeout_then_retry`,
  `retries_exhausted`, `unknown_outcome`, `cancel_after_wave`, `slow_verification`) and are deterministic.
- Duplicate messages: replay of the same `Idempotency-Key` returns the stored run (`test_api.py`).
- Partial completion: cancellation and deadline tests leave some tasks succeeded and the rest settled.
- Regression evaluation on a versioned dataset, and load tests with declared concurrency: **not done**.

## Historical unverified items

- **Docker Compose**: not built or run; `docker compose config` was not executed (Docker unresponsive). Only the YAML structure was parsed.
- **Dockerfile builds**: not built. The wheel install was checked with `pip wheel`.
- **Live Azure OpenAI**: not reachable. The planner is tested only against an httpx mock transport.
  Managed identity token acquisition was not exercised against Azure.
- **Azure Bicep**: not compiled (no `az` or Bicep CLI here).
- **Traces**: spans are created but no collector or Jaeger was run; trace query not shown.
- **Performance**: no p50, p95 or p99 latency or throughput measurement; no load test.
- **nginx routing inside the UI container**: the `nginx.conf.template` was not run in a container.
- **Component DOM tests**: Vitest's jsdom and happy-dom environments could not load modules under this
  folder path (it contains a colon), so UI interaction is covered by the Playwright spec and pure-logic tests only.
- **Mobile layout**: no mobile screenshot was taken; the layout uses the shared responsive rules from the reference project.
- **Screenshots of the Compose-served UI**: taken from the native `vite preview` server, not the nginx container.
