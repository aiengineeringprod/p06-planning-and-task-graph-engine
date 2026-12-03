"""FastAPI application: authentication, idempotent run submission, cancellation, observability.

Every run is: authenticate -> check identity -> reserve idempotency row -> plan -> validate
-> execute under a deadline (LangGraph loop) -> persist. Each step is a span. Proposals that
fail validation are persisted as `rejected` and returned as a 422 with a stable code.
"""

import hashlib
import hmac
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Annotated
from uuid import UUID, uuid4

import httpx
from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import SQLAlchemyError

from . import planners
from .config import Settings
from .contracts import (
    CONTRACT_VERSION,
    ERROR_TAXONOMY,
    POLICY_VERSION,
    AuditEvent,
    DomainError,
    ErrorInfo,
    ErrorResponse,
    PlannerInfo,
    Principal,
    RunRecord,
    RunRequest,
    TaxonomyEntry,
    TemplateInfo,
    ToolInfo,
    ValidateRequest,
    ValidationReport,
    category_for,
)
from .graph.validate import validate_proposal
from .planners import fixture
from .runtime.context import RunContext
from .runtime.engine import message_for, run_plan, task_views
from .runtime.scenarios import plan_for
from .store import Store
from .telemetry import configure_tracing, run_latency, runs, tracer
from .tools.registry import REGISTRY

logger = logging.getLogger("p06")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)

SOURCE_MODULES = {
    "contracts": "contracts.py",
    "config": "config.py",
    "graph_model": "graph/model.py",
    "graph_validate": "graph/validate.py",
    "graph_layers": "graph/layers.py",
    "graph_scheduler": "graph/scheduler.py",
    "runtime_context": "runtime/context.py",
    "runtime_executor": "runtime/executor.py",
    "runtime_engine": "runtime/engine.py",
    "runtime_policy": "runtime/policy.py",
    "runtime_scenarios": "runtime/scenarios.py",
    "planners": "planners/__init__.py",
    "planner_fixture": "planners/fixture.py",
    "planner_azure_openai": "planners/azure_openai.py",
    "store": "store.py",
    "main": "main.py",
}


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError(401, "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key")


Identity = Annotated[Principal, Depends(authenticate)]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\w.-]+$")]


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        app.state.settings = configured
        app.state.store = Store(configured.database_url, configured.stale_after_seconds)
        app.state.http = httpx.AsyncClient(timeout=20)
        app.state.active_runs = {}
        app.state.inflight = 0
        tracing = configure_tracing()
        try:
            await app.state.store.initialize()
            yield
        finally:
            for ctx in list(app.state.active_runs.values()):
                ctx.cancel_requested = True
            await app.state.store.close()
            await app.state.http.aclose()
            if tracing:
                tracing.shutdown()

    app = FastAPI(
        title="P06 | Planning and Task Graph Engine",
        version="1.0.0",
        description=(
            "Turns a goal into a validated dependency graph, then schedules the eligible tasks under a "
            "deadline, a tool-call budget and least-privilege policy. Proposals from any planner (including "
            "a model) are validated before use. Every run is persisted with its timeline, attempts and an "
            "audit trail. All operations require X-API-Key. POST /api/v1/runs requires Idempotency-Key."
        ),
        lifespan=lifespan,
        responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 429, 500, 503)},
        swagger_ui_parameters={"persistAuthorization": False},
        openapi_tags=[
            {"name": "Runs", "description": "Submit a goal, read run records, request cancellation."},
            {
                "name": "Planning",
                "description": "Validate a proposed graph without executing it; planners and templates.",
            },
            {"name": "Catalogue", "description": "Registered tools and their least-privilege requirements."},
            {"name": "Contracts", "description": "Error taxonomy and contract version."},
            {"name": "Operations", "description": "Health, readiness and metrics."},
            {"name": "Knowledge", "description": "Allowlisted learning source."},
            {"name": "Session", "description": "Authenticated identity."},
        ],
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_response(request: Request, status: int, code: str, message: str):
        return JSONResponse(
            status_code=status,
            content={
                "error": {"code": code, "message": message},
                "request_id": getattr(request.state, "request_id", str(uuid4())),
            },
        )

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        logger.warning("request_rejected code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo request input: goals and titles are user content.
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())
        logger.warning("validation_rejected request_id=%s", request.state.request_id)
        return error_response(request, 422, "VALIDATION_FAILED", f"Invalid fields: {fields}")

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error("request_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id)
        return error_response(request, 500, "INTERNAL_FAILURE", "See server logs using request_id")

    @app.get("/health/live", tags=["Operations"], summary="Process liveness")
    async def live() -> dict[str, str]:
        return {"status": "alive", "version": "1.0.0", "contract": CONTRACT_VERSION}

    @app.get("/health/ready", tags=["Operations"], summary="Database readiness")
    async def ready(request: Request) -> dict[str, str]:
        try:
            await request.app.state.store.ready()
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            logger.error("readiness_failed type=%s", type(exc).__name__)
            raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready") from exc
        return {"status": "ready"}

    @app.get("/api/v1/session", tags=["Session"], summary="Authenticated identity")
    async def session(principal: Identity) -> Principal:
        return principal

    @app.get(
        "/api/v1/planners",
        response_model=list[PlannerInfo],
        tags=["Planning"],
        summary="Planners and whether each is configured",
        description=(
            "Fixture and supplied planners are always available. "
            "The Azure planner needs endpoint and deployment settings."
        ),
    )
    async def list_planners(request: Request, principal: Identity) -> list[PlannerInfo]:
        cfg = request.app.state.settings
        azure_ready = bool(cfg.model_provider == "azure_openai" and cfg.azure_endpoint and cfg.azure_chat_deployment)
        return [
            PlannerInfo(
                name="fixture",
                configured=True,
                version=fixture.VERSION,
                description="Deterministic templates and adversarial fixtures. No model call.",
            ),
            PlannerInfo(
                name="supplied",
                configured=True,
                version="supplied-v1",
                description="A proposal the caller provides. Validated exactly like model output.",
            ),
            PlannerInfo(
                name="azure_openai",
                configured=azure_ready,
                version=planners.azure_openai.VERSION,
                description="Azure OpenAI chat returning a JSON graph. Requires live configuration.",
            ),
        ]

    @app.get(
        "/api/v1/templates",
        response_model=list[TemplateInfo],
        tags=["Planning"],
        summary="Fixture plan templates",
        description="Each template is a validated proposal the UI can preview as a DAG before a run.",
    )
    async def templates(principal: Identity) -> list[TemplateInfo]:
        return [TemplateInfo.model_validate(item) for item in fixture.template_info()]

    @app.get(
        "/api/v1/tools",
        response_model=list[ToolInfo],
        tags=["Catalogue"],
        summary="Registered tools with least-privilege requirements",
    )
    async def tools(principal: Identity) -> list[ToolInfo]:
        return [
            ToolInfo(
                name=module.SPEC.name,
                description=module.SPEC.description,
                min_role=module.SPEC.min_role,
                side_effect=module.SPEC.side_effect,
                idempotent=module.SPEC.idempotent,
                duration_ms=module.SPEC.duration_ms,
            )
            for module in REGISTRY.values()
        ]

    @app.post(
        "/api/v1/plans/validate",
        response_model=ValidationReport,
        tags=["Planning"],
        summary="Validate a proposed graph without running it",
        description="Returns every structural issue with a stable code, plus the layers the scheduler would use.",
    )
    async def validate_plan(body: ValidateRequest, principal: Identity) -> ValidationReport:
        return validate_proposal(body.proposal, body.limits, REGISTRY.keys())

    @app.get(
        "/api/v1/taxonomy",
        response_model=list[TaxonomyEntry],
        tags=["Contracts"],
        summary="Normalised error taxonomy",
    )
    async def taxonomy(principal: Identity) -> list[TaxonomyEntry]:
        return [
            TaxonomyEntry(category=category, retryable=retryable, http_status=status, meaning=meaning)
            for category, (retryable, status, meaning) in ERROR_TAXONOMY.items()
        ]

    @app.get("/metrics", tags=["Operations"], summary="Operator-only Prometheus metrics")
    async def metrics(principal: Identity) -> Response:
        if principal.role != "operator":
            raise DomainError(403, "OPERATOR_REQUIRED", "Metrics require an operator identity")
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    @app.post(
        "/api/v1/runs",
        response_model=RunRecord,
        status_code=201,
        tags=["Runs"],
        summary="Plan and execute a goal as a validated task graph",
        description=(
            "Plans, validates and runs the graph under the request limits. Returns 201 with the full run "
            "record for every accepted run, including failed, blocked, cancelled and unknown-outcome runs. "
            "Returns 422 with a stable code when the proposal is rejected (the rejected run is still stored). "
            "Replaying the same Idempotency-Key and payload returns the stored record with 200. Reusing the key "
            "with a different payload returns 409."
        ),
        responses={201: {"description": "Run recorded with its final status"}},
    )
    async def create_run(
        body: RunRequest,
        request: Request,
        response: Response,
        principal: Identity,
        idempotency_key: IdempotencyKey,
    ) -> RunRecord:
        if body.tenant_id != principal.tenant_id or body.caller_id != principal.caller_id:
            raise DomainError(403, "IDENTITY_MISMATCH", "Tenant and caller must match the credential")
        state = request.app.state
        cfg: Settings = state.settings
        fingerprint = body.fingerprint()
        if state.inflight >= cfg.max_concurrent_runs:
            raise DomainError(429, "CAPACITY_EXHAUSTED", "Concurrent run limit reached; retry later")
        state.inflight += 1
        started = perf_counter()
        try:
            with tracer.start_as_current_span("ingress") as span:
                trace_id = f"{span.get_span_context().trace_id:032x}"
                record = RunRecord(
                    id=str(uuid4()),
                    tenant_id=principal.tenant_id,
                    caller_id=principal.caller_id,
                    idempotency_key=idempotency_key,
                    purpose=body.purpose,
                    correlation_id=body.correlation_id,
                    planner=body.planner,
                    template=body.template if body.planner == "fixture" else None,
                    scenario=body.scenario,
                    planner_version="pending",
                    goal_sha256=hashlib.sha256(body.goal.encode()).hexdigest(),
                    goal_chars=len(body.goal),
                    request_fingerprint=fingerprint,
                    status="running",
                    limits=body.limits,
                    tool_call_budget=body.limits.tool_call_budget,
                    trace_id=trace_id,
                    created_at=datetime.now(UTC),
                )
                stored, created = await state.store.begin(record, fingerprint)
            if not created:
                if stored.status == "rejected" and stored.error:
                    raise DomainError(422, stored.error.code, stored.error.message)
                response.status_code = 200
                response.headers["Location"] = f"/api/v1/runs/{stored.id}"
                return stored

            with tracer.start_as_current_span("plan") as span:
                span.set_attribute("planner.name", body.planner)
                try:
                    plan_result = await planners.plan(body, cfg, state.http)
                except DomainError as exc:
                    await _reject(state, record, exc.code, exc.message)
                    raise
            record.planner_version = plan_result.planner_version
            proposal = plan_result.proposal

            with tracer.start_as_current_span("validate") as span:
                report = validate_proposal(proposal, body.limits, REGISTRY.keys())
                span.set_attribute("validation.valid", report.valid)
            if not report.valid:
                first = report.issues[0]
                message = f"{len(report.issues)} issue(s): {first.message}"
                await _reject(state, record, first.code, message)
                raise DomainError(422, first.code, message)

            record.layers = report.layers
            ctx = RunContext.create(
                run_id=record.id,
                role=principal.role,
                proposal=proposal,
                limits=body.limits,
                plan=plan_for(body.scenario),
                scenario=body.scenario,
                backoff_base=cfg.backoff_base_seconds,
                backoff_cap=cfg.backoff_cap_seconds,
            )
            ctx.record_audit("api", "run.accepted", "accepted")
            state.active_runs[record.id] = ctx
            try:
                outcome = await run_plan(ctx, body.limits.deadline_seconds)
            finally:
                state.active_runs.pop(record.id, None)

            elapsed = perf_counter() - started
            record.status = outcome.status
            record.tasks = task_views(ctx)
            record.timeline = ctx.timeline
            record.audit = ctx.audit
            record.tool_calls = ctx.tool_calls
            record.policy_denials = ctx.policy_denials
            record.latency_ms = round(elapsed * 1000, 2)
            record.completed_at = datetime.now(UTC)
            if outcome.error_code:
                record.error = ErrorInfo(
                    category=category_for(outcome.error_code),
                    code=outcome.error_code,
                    message=message_for(outcome.error_code),
                )
            await state.store.save(record)
            runs.labels(status=record.status, planner=body.planner).inc()
            run_latency.observe(elapsed)
            logger.info("run_finished id=%s status=%s tool_calls=%s", record.id, record.status, record.tool_calls)
            return record
        finally:
            state.inflight -= 1

    @app.get(
        "/api/v1/runs",
        response_model=list[RunRecord],
        tags=["Runs"],
        summary="Latest 50 runs in the authenticated tenant",
    )
    async def list_runs(request: Request, principal: Identity) -> list[RunRecord]:
        return await request.app.state.store.list(principal.tenant_id)

    @app.get(
        "/api/v1/runs/{run_id}",
        response_model=RunRecord,
        tags=["Runs"],
        summary="One run with its graph state, timeline, attempts and audit trail",
    )
    async def get_run(run_id: UUID, request: Request, principal: Identity) -> RunRecord:
        return await request.app.state.store.get(str(run_id), principal.tenant_id)

    @app.post(
        "/api/v1/runs/{run_id}/cancel",
        response_model=RunRecord,
        status_code=202,
        tags=["Runs"],
        summary="Request cancellation of an active run",
        description=(
            "Cancellation takes effect at the next scheduling point: pending and ready tasks become cancelled; "
            "tasks already running finish their attempt. Only the run's owner or an operator may cancel."
        ),
        responses={202: {"description": "Cancellation requested"}},
    )
    async def cancel_run(run_id: UUID, request: Request, principal: Identity) -> RunRecord:
        state = request.app.state
        record = await state.store.get(str(run_id), principal.tenant_id)
        if principal.role != "operator" and record.caller_id != principal.caller_id:
            raise DomainError(403, "AUTHORIZATION_DENIED", "Only the run owner or an operator may cancel")
        ctx: RunContext | None = state.active_runs.get(str(run_id))
        if ctx is None or record.status != "running":
            raise DomainError(409, "RUN_NOT_CANCELLABLE", "Run is not active")
        ctx.cancel_requested = True
        ctx.record_audit(principal.caller_id, "run.cancel_requested", "accepted")
        return record

    @app.get("/api/v1/code/{module}", tags=["Knowledge"], summary="Allowlisted learning source")
    async def code(module: str, principal: Identity) -> dict[str, str]:
        if module not in SOURCE_MODULES:
            raise DomainError(404, "MODULE_NOT_FOUND", f"Choose one of: {', '.join(SOURCE_MODULES)}")
        path = Path(__file__).parent / SOURCE_MODULES[module]
        return {"module": f"app/{SOURCE_MODULES[module]}", "source": path.read_text()}

    return app


async def _reject(state, record: RunRecord, code: str, message: str) -> None:
    record.status = "rejected"
    record.error = ErrorInfo(category=category_for(code), code=code, message=message)
    record.completed_at = datetime.now(UTC)
    record.audit.append(
        AuditEvent(
            at=datetime.now(UTC), actor="planner", action="plan.rejected", outcome=code, policy_version=POLICY_VERSION
        )
    )
    await state.store.save(record)
    runs.labels(status="rejected", planner=record.planner).inc()
    logger.warning("plan_rejected id=%s code=%s", record.id, code)


app = create_app()
