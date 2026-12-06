# P06 | Planning and Task Graph Engine

Turns a goal into a validated dependency graph, then runs only the tasks whose dependencies have
succeeded, under a deadline, a tool-call budget and least-privilege policy. The UI shows the graph
as an animated DAG that replays the recorded timeline.

## Run with Docker Compose (primary path)

> The original build ran natively while Docker was unavailable. Newer isolated
> fixture Compose/browser results are recorded in [the verification report](docs/verification.md).

```sh
cd p06-planning-and-task-graph-engine
cp .env.example .env            # then replace every value: openssl rand -hex 32
docker compose config --quiet   # validates compose.yaml and .env
docker compose up --build -d
curl -s http://127.0.0.1:5206/health/ready     # {"status":"ready"}
open http://127.0.0.1:5206                     # UI; paste P06_API_KEY from .env
```

Services: `db` (PostgreSQL 16), `api` (FastAPI, internal only), `ui` (nginx on `127.0.0.1:5206`,
proxies `/api` to the API), `tracing` (Jaeger on `127.0.0.1:16706`). Run the tests in containers with
`docker compose --profile test run --rm tests` and `docker compose --profile test run --rm ui-tests`.

Stop with `docker compose down`. Add `-v` only if you want to delete the run history.

## What you can see

Screenshots captured from the running UI (Playwright, fixture mode):

| Plan Lab: animated run graph and preview | Run History |
| --- | --- |
| ![Plan Lab](docs/screenshots/plan-lab.png) | ![Run History](docs/screenshots/run-history.png) |

| Knowledge Base | API Explorer |
| --- | --- |
| ![Knowledge Base](docs/screenshots/knowledge-base.png) | ![API Explorer](docs/screenshots/api-explorer.png) |

| Check My Understanding |
| --- |
| ![Check My Understanding](docs/screenshots/understanding.png) |

## Architecture

```text
Goal + caller ──► API (auth, identity match, Idempotency-Key)
                    │
                    ▼
        Planner (fixture | supplied | azure_openai)   ← every output is a proposal
                    │
                    ▼
        Validator: limits, duplicate ids, dangling ids, cycles, registered tools
                    │  (refusal → 422 with a stable code; the rejected run is stored)
                    ▼
        LangGraph loop under the run deadline:
          schedule ─► dispatch (policy gate → attempt → bounded retry) ─► schedule … ─► finish
                    │
                    ▼
        PostgreSQL run record: tasks, attempts, timeline, audit trail, metrics, trace id
```

Details, the state machine and the failure semantics are in [docs/architecture.md](docs/architecture.md).
Decisions are in [docs/ADR](docs/ADR).

## Local run without Docker (what was verified)

Requires Python 3.11+, Node 22+ and a PostgreSQL 16/17 server with databases `p06` and `p06_test`.
Create the virtual environment outside any path containing `:` if your tooling dislikes it.

```sh
# Backend
cd backend
python3.11 -m venv .venv && .venv/bin/pip install -e '.[test]'
export DATABASE_URL='postgresql+asyncpg://USER:PASS@127.0.0.1:5432/p06'
export AUTH_KEYS='{"<engineer key, 32+ chars>":{"tenant_id":"learning-lab","caller_id":"local-engineer","role":"engineer"},"<operator key, 32+ chars>":{"tenant_id":"learning-lab","caller_id":"local-operator","role":"operator"}}'
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8006
TEST_DATABASE_URL='postgresql+asyncpg://USER:PASS@127.0.0.1:5432/p06_test' .venv/bin/python -m pytest

# Frontend (the Vite preview proxies /api to 127.0.0.1:8006 and serves the UI on 5206)
cd ../frontend
npm ci
node node_modules/typescript/bin/tsc --noEmit
node node_modules/vitest/vitest.mjs run
node node_modules/vite/bin/vite.js build
node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 5206 --strictPort

# End-to-end and screenshots (needs the running stack)
P06_API_KEY='<engineer key>' node node_modules/@playwright/test/cli.js test
```

Use `node node_modules/...` rather than `npx` when the project path contains a colon.

## Using the API

- Interactive docs: `http://127.0.0.1:5206/docs` (Swagger UI), raw spec `/openapi.json`,
  exported copy in [api/openapi.json](api/openapi.json).
- Every call needs `X-API-Key`. `POST /api/v1/runs` also needs `Idempotency-Key`.
- Example:

```sh
curl -s -X POST http://127.0.0.1:5206/api/v1/runs \
  -H "X-API-Key: $P06_API_KEY" -H "Idempotency-Key: demo-1" -H "Content-Type: application/json" \
  -d '{"tenant_id":"learning-lab","caller_id":"local-engineer","purpose":"Demo",
       "goal":"Prepare the release checklist","planner":"fixture","template":"release_checklist",
       "scenario":"transient_failure","limits":{"deadline_seconds":5}}'
```

Errors use `{"error":{"code","message"},"request_id"}`. Codes are listed at `GET /api/v1/taxonomy`.

## Tests

| Suite | Command | Result (this workspace) |
| --- | --- | --- |
| Backend unit (no database) | `pytest tests/unit` | 68 passed |
| Backend API and durability (PostgreSQL) | `TEST_DATABASE_URL=… pytest tests/test_api.py` | 21 passed |
| Frontend logic (Vitest) | `node node_modules/vitest/vitest.mjs run` | 27 passed |
| Typecheck | `node node_modules/typescript/bin/tsc --noEmit` | clean |
| Browser end-to-end | Playwright (see above) | 1 passed, 5 screenshots |

The mapping from each PRD acceptance criterion to a test is in [docs/verification.md](docs/verification.md).

## Security

- Identity comes only from the API key. The body must repeat tenant and caller, and a mismatch is 403.
  Planner output cannot set identity: every proposal model forbids extra fields.
- Deny by default: tools must be in the registry, and each tool's minimum role is checked at the
  policy gate immediately before every attempt. Engineers cannot run the operator-only `publish_notice`.
- Untrusted text (goals, titles, model replies) is data. Goals are stored as SHA-256 and length only.
- Cross-tenant reads and cancels return 404. `/metrics` is operator-only.
- Secrets: `.env` is git-ignored and mode 600; the Azure planner uses managed identity when no key is set.
- Threat model, residual risks and human intervention paths are in [docs/architecture.md](docs/architecture.md).

## Troubleshooting

- **`/health/ready` returns 503**: the API cannot reach PostgreSQL. Check `DATABASE_URL` and that the
  database accepts TCP connections. In Compose, `docker compose logs db`.
- **`AUTH_KEYS` refused at start-up**: every key must be at least 32 characters and must not start with `replace-`.
- **Run returns 422 `GRAPH_CYCLE` / `UNKNOWN_TOOL`**: that is the validator working. The rejected run is in
  Run History with its issue. Use the `cyclic_proposal` or `unknown_tool` scenario to see it on purpose.
- **Run returns `POLICY_DENIED` as an engineer**: the template needs the operator role. Use the operator key,
  or pick `release_checklist`.
- **Run returns 503 `PLANNER_NOT_CONFIGURED`**: `planner=azure_openai` needs `MODEL_PROVIDER=azure_openai`
  and an endpoint and chat deployment. Fixture mode is the default and needs nothing.
- **Replay does not animate**: reduced motion is on in your OS settings; the replay jumps to the final state by design.
- **Vitest DOM tests cannot load**: in this workspace the jsdom and happy-dom environments failed to resolve
  modules under a path that contains a colon. Component logic that needs no DOM is tested in Node; UI interactions
  are covered by the Playwright spec.
- **Port already in use**: 5206 (UI), 8006 (native API), 16706 (Jaeger) are the fixed ports.

## Known limitations and deferred controls

- The original native build did not run Compose; see current verification for fixture container evidence.
- Not verified: live Azure OpenAI; the Azure Bicep template (no `az` CLI here);
  OpenTelemetry trace export to a collector; load and latency percentiles (PRD section 6 targets).
- Tools are simulated. `publish_notice` does not contact any external system.
- Stale running rows are reconciled to `unknown_outcome` at start-up; there is no background reconciler.
- Cancellation is cooperative at scheduling points; a running attempt is not interrupted.
- Run records are retained indefinitely; retention and deletion rules are not implemented.
- The Model Context Protocol (MCP) is not used: this planner has no external tool server to expose.
- See [docs/architecture.md](docs/architecture.md) for the full list of deferred production controls.

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
This project also runs Playwright scenarios; install frontend dependencies and Chromium before running locally.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p06 --browser
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
