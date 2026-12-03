"""API contract, authorization, tenant isolation, idempotency and durability.

These need PostgreSQL. Set TEST_DATABASE_URL to a database whose name starts with p06_test.
Without it these tests are skipped and reported as not run.
"""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.contracts import Limits, Principal, RunRecord
from app.main import create_app
from app.store import Store

KEY_ENGINEER = "test-eng-" + "a" * 40
KEY_OTHER_TENANT = "test-oth-" + "b" * 40
KEY_OPERATOR = "test-ops-" + "c" * 40

pytestmark = pytest.mark.db


def _database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set; database-backed API tests were not run")
    if not url.rsplit("/", 1)[-1].startswith("p06_test"):
        pytest.fail("TEST_DATABASE_URL must point at a database whose name starts with p06_test")
    return url


@pytest.fixture
async def client():
    tenant = f"test-{uuid4().hex[:12]}"
    settings = Settings(
        database_url=_database_url(),
        auth_keys={
            KEY_ENGINEER: Principal(tenant_id=tenant, caller_id="engineer", role="engineer"),
            KEY_OTHER_TENANT: Principal(tenant_id=f"other-{tenant}", caller_id="intruder", role="engineer"),
            KEY_OPERATOR: Principal(tenant_id=tenant, caller_id="ops", role="operator"),
        },
        backoff_base_seconds=0.0,
        backoff_cap_seconds=0.0,
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            yield http, app, tenant


def headers(key: str = KEY_ENGINEER, idem: str | None = None) -> dict[str, str]:
    values = {"X-API-Key": key}
    if idem:
        values["Idempotency-Key"] = idem
    return values


def body(tenant: str, **changes) -> dict:
    values = {
        "tenant_id": tenant,
        "caller_id": "engineer",
        "purpose": "Contract validation run",
        "goal": "Prepare the release checklist",
        "planner": "fixture",
        "template": "release_checklist",
        "scenario": "none",
        "limits": {"deadline_seconds": 5},
    }
    values.update(changes)
    return values


async def test_requests_without_a_valid_key_are_refused(client):
    http, _, tenant = client
    assert (await http.get("/api/v1/session")).status_code == 401
    response = await http.get("/api/v1/session", headers=headers(key="wrong-key"))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


async def test_session_returns_the_authenticated_principal(client):
    http, _, tenant = client
    session = (await http.get("/api/v1/session", headers=headers())).json()
    assert session == {"tenant_id": tenant, "caller_id": "engineer", "role": "engineer"}


async def test_clean_run_succeeds_and_stores_no_goal_text(client):
    http, _, tenant = client
    response = await http.post("/api/v1/runs", json=body(tenant), headers=headers(idem="run-clean-1"))
    assert response.status_code == 201
    record = RunRecord.model_validate(response.json())
    assert record.status == "succeeded" and len(record.tasks) == 5
    assert record.timeline and record.audit
    assert "goal" not in response.json() and record.goal_chars == len("Prepare the release checklist")
    assert record.contract_version == "p06.v1" and record.policy_version.startswith("policy-")


async def test_same_key_and_payload_replays_the_stored_record_with_200(client):
    http, _, tenant = client
    first = await http.post("/api/v1/runs", json=body(tenant), headers=headers(idem="replay-1"))
    second = await http.post("/api/v1/runs", json=body(tenant), headers=headers(idem="replay-1"))
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]


async def test_same_key_with_different_payload_is_a_conflict(client):
    http, _, tenant = client
    await http.post("/api/v1/runs", json=body(tenant), headers=headers(idem="conflict-1"))
    response = await http.post(
        "/api/v1/runs", json=body(tenant, goal="A different goal"), headers=headers(idem="conflict-1")
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


async def test_body_identity_must_match_the_credential(client):
    http, _, tenant = client
    response = await http.post(
        "/api/v1/runs", json=body(tenant, tenant_id="someone-else"), headers=headers(idem="mismatch-1")
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "IDENTITY_MISMATCH"


async def test_engineer_run_of_operator_tool_is_denied_least_privilege(client):
    http, _, tenant = client
    response = await http.post(
        "/api/v1/runs",
        json=body(tenant, template="incident_triage"),
        headers=headers(idem="denied-1"),
    )
    assert response.status_code == 201
    record = response.json()
    assert record["status"] == "failed" and record["error"]["code"] == "POLICY_DENIED"
    assert record["policy_denials"] == 1
    notify = next(task for task in record["tasks"] if task["id"] == "notify")
    assert notify["state"] == "denied"


async def test_operator_runs_the_same_incident_plan_to_success(client):
    http, _, tenant = client
    response = await http.post(
        "/api/v1/runs",
        json=body(tenant, template="incident_triage", caller_id="ops"),
        headers=headers(KEY_OPERATOR, idem="operator-1"),
    )
    assert response.json()["status"] == "succeeded"


async def test_cyclic_proposal_is_rejected_with_422_and_stored_as_rejected(client):
    http, _, tenant = client
    response = await http.post(
        "/api/v1/runs", json=body(tenant, scenario="cyclic_proposal"), headers=headers(idem="cycle-1")
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "GRAPH_CYCLE"
    stored = await http.get("/api/v1/runs", headers=headers())
    assert any(item["status"] == "rejected" for item in stored.json())
    replay = await http.post(
        "/api/v1/runs", json=body(tenant, scenario="cyclic_proposal"), headers=headers(idem="cycle-1")
    )
    assert replay.status_code == 422


async def test_unknown_tool_in_a_supplied_graph_is_rejected_with_422(client):
    http, _, tenant = client
    proposal = {"tasks": [{"id": "shell", "title": "Run a command", "tool": "shell_exec", "depends_on": []}]}
    response = await http.post(
        "/api/v1/runs",
        json=body(tenant, planner="supplied", template=None, proposal=proposal),
        headers=headers(idem="tool-1"),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNKNOWN_TOOL"


async def test_out_of_bounds_limits_fail_schema_validation(client):
    http, _, tenant = client
    response = await http.post(
        "/api/v1/runs", json=body(tenant, limits={"max_tasks": 999}), headers=headers(idem="limits-1")
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_malformed_idempotency_key_is_refused(client):
    http, _, tenant = client
    response = await http.post("/api/v1/runs", json=body(tenant), headers=headers(idem="bad key with spaces"))
    assert response.status_code == 422


async def test_other_tenants_cannot_read_or_cancel_a_run(client):
    http, _, tenant = client
    created = (await http.post("/api/v1/runs", json=body(tenant), headers=headers(idem="iso-1"))).json()
    run_id = created["id"]
    assert (await http.get(f"/api/v1/runs/{run_id}", headers=headers(KEY_OTHER_TENANT))).status_code == 404
    other_cancel = await http.post(f"/api/v1/runs/{run_id}/cancel", headers=headers(KEY_OTHER_TENANT))
    assert other_cancel.status_code == 404
    listing = (await http.get("/api/v1/runs", headers=headers(KEY_OTHER_TENANT))).json()
    assert all(item["id"] != run_id for item in listing)


async def test_cancel_of_an_active_run_settles_remaining_tasks(client):
    http, app, tenant = client
    run = asyncio.create_task(
        http.post(
            "/api/v1/runs",
            json=body(tenant, scenario="slow_verification", limits={"deadline_seconds": 10}),
            headers=headers(idem="cancel-1"),
        )
    )
    run_id = None
    for _ in range(500):
        if app.state.active_runs:
            run_id = next(iter(app.state.active_runs))
            break
        await asyncio.sleep(0.005)
    assert run_id is not None
    cancel = await http.post(f"/api/v1/runs/{run_id}/cancel", headers=headers())
    assert cancel.status_code == 202
    record = (await run).json()
    assert record["status"] == "cancelled" and record["error"]["code"] == "RUN_CANCELLED"
    assert any(task["state"] == "cancelled" for task in record["tasks"])


async def test_cancel_after_completion_is_a_conflict(client):
    http, _, tenant = client
    created = (await http.post("/api/v1/runs", json=body(tenant), headers=headers(idem="late-1"))).json()
    response = await http.post(f"/api/v1/runs/{created['id']}/cancel", headers=headers())
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "RUN_NOT_CANCELLABLE"


async def test_validate_endpoint_reports_layers_for_a_valid_graph_and_issues_for_a_cycle(client):
    http, _, _ = client
    good = {
        "proposal": {
            "tasks": [
                {"id": "root", "title": "Start", "tool": "read_inventory", "depends_on": []},
                {"id": "leaf", "title": "End", "tool": "verify_checks", "depends_on": ["root"]},
            ]
        }
    }
    ok = (await http.post("/api/v1/plans/validate", json=good, headers=headers())).json()
    assert ok["valid"] and ok["layers"] == [["root"], ["leaf"]]
    cyclic = {
        "proposal": {
            "tasks": [
                {"id": "aa", "title": "A", "tool": "read_inventory", "depends_on": ["bb"]},
                {"id": "bb", "title": "B", "tool": "read_inventory", "depends_on": ["aa"]},
            ]
        }
    }
    bad = (await http.post("/api/v1/plans/validate", json=cyclic, headers=headers())).json()
    assert not bad["valid"] and bad["issues"][0]["code"] == "GRAPH_CYCLE"


async def test_metrics_are_operator_only(client):
    http, _, _ = client
    assert (await http.get("/metrics", headers=headers())).status_code == 403
    response = await http.get("/metrics", headers=headers(KEY_OPERATOR))
    assert response.status_code == 200 and "p06_runs" in response.text


async def test_health_ready_checks_the_database(client):
    http, _, _ = client
    assert (await http.get("/health/ready")).json() == {"status": "ready"}


async def test_catalogue_endpoints_list_tools_templates_planners_and_taxonomy(client):
    http, _, _ = client
    tools = (await http.get("/api/v1/tools", headers=headers())).json()
    assert {tool["name"] for tool in tools} >= {"read_inventory", "publish_notice"}
    templates = (await http.get("/api/v1/templates", headers=headers())).json()
    assert len(templates) == 3 and all(t["proposal"]["tasks"] for t in templates)
    planners = (await http.get("/api/v1/planners", headers=headers())).json()
    assert {p["name"]: p["configured"] for p in planners}["fixture"] is True
    taxonomy = (await http.get("/api/v1/taxonomy", headers=headers())).json()
    assert {entry["category"] for entry in taxonomy} >= {"validation", "unknown_remote_outcome"}


async def test_code_endpoint_serves_only_allowlisted_modules(client):
    http, _, _ = client
    ok = (await http.get("/api/v1/code/runtime_engine", headers=headers())).json()
    assert ok["module"] == "app/runtime/engine.py" and "StateGraph" in ok["source"]
    assert (await http.get("/api/v1/code/config_secrets", headers=headers())).status_code == 404


async def test_run_records_survive_a_restart_and_stale_rows_become_unknown(client):
    _, app, tenant = client
    store: Store = app.state.store
    record = RunRecord(
        id=str(uuid4()),
        tenant_id=tenant,
        caller_id="engineer",
        idempotency_key=f"stale-{uuid4().hex[:8]}",
        purpose="Stale reconciliation",
        correlation_id=None,
        planner="fixture",
        template="release_checklist",
        scenario="none",
        planner_version="fixture-templates-v1",
        goal_sha256="0" * 64,
        goal_chars=5,
        request_fingerprint="f" * 64,
        status="running",
        limits=Limits(),
        tool_call_budget=32,
        trace_id="0" * 32,
        created_at=datetime.now(UTC) - timedelta(seconds=600),
    )
    await store.begin(record, "f" * 64)
    reopened = Store(_database_url(), stale_after_seconds=60)
    try:
        await reopened.initialize()
        stored = await reopened.get(record.id, tenant)
    finally:
        await reopened.close()
    assert stored.status == "unknown_outcome"
    assert stored.error and stored.error.code == "UNKNOWN_REMOTE_OUTCOME"
