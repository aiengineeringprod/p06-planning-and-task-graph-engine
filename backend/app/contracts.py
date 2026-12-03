"""Versioned contracts for the planning and task-graph engine (contract p06.v1).

Goals, model output and caller-supplied proposals are untrusted. Every proposal model uses
extra="forbid", so no field can carry tenant, caller or role identity. Tenant and caller come
only from the authenticated principal; the request body must repeat them and they must match.
"""

import hashlib
import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CONTRACT_VERSION = "p06.v1"
POLICY_VERSION = "policy-2026.12-1"

Role = Literal["engineer", "operator"]
Planner = Literal["fixture", "supplied", "azure_openai"]
Template = Literal["release_checklist", "data_pipeline", "incident_triage"]
Scenario = Literal[
    "none",
    "transient_failure",
    "timeout_then_retry",
    "retries_exhausted",
    "unknown_outcome",
    "cancel_after_wave",
    "slow_verification",
    "cyclic_proposal",
    "unknown_tool",
]
TaskState = Literal[
    "pending",
    "ready",
    "running",
    "succeeded",
    "failed",
    "blocked",
    "denied",
    "unknown_outcome",
    "cancelled",
]
RunStatus = Literal["running", "succeeded", "failed", "cancelled", "deadline_exceeded", "unknown_outcome", "rejected"]
TASK_ID_PATTERN = r"^[a-z][a-z0-9_]{1,39}$"
TOOL_PATTERN = r"^[a-z][a-z0-9_]{0,39}$"


class DomainError(Exception):
    """An expected, client-facing failure rendered as {"error": {code, message}, request_id}."""

    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.code = code
        self.message = message
        super().__init__(f"{status} {code}")


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str = Field(min_length=1, max_length=80, examples=["learning-lab"])
    caller_id: str = Field(min_length=1, max_length=80, examples=["local-engineer"])
    role: Role = Field(examples=["engineer"])


class ErrorBody(BaseModel):
    code: str = Field(examples=["GRAPH_CYCLE"])
    message: str = Field(examples=["1 issue(s): task 'verify' is part of a dependency cycle"])


class ErrorResponse(BaseModel):
    error: ErrorBody
    request_id: str = Field(examples=["5b1f0c4e-2a7d-4f0b-9c3e-8d2a6e1f7a10"])


class ErrorInfo(BaseModel):
    category: str = Field(examples=["validation"])
    code: str = Field(examples=["GRAPH_CYCLE"])
    message: str


class Limits(BaseModel):
    """Bounded execution limits. Every value has a hard ceiling; out-of-range values are refused."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "max_tasks": 12,
                    "max_depth": 6,
                    "max_attempts": 2,
                    "max_parallel": 4,
                    "tool_call_budget": 32,
                    "deadline_seconds": 10,
                }
            ]
        },
    )

    max_tasks: int = Field(12, ge=1, le=32, description="Largest graph accepted.")
    max_depth: int = Field(6, ge=1, le=8, description="Longest dependency chain, counted in tasks.")
    max_attempts: int = Field(2, ge=1, le=3, description="Attempts per task, including the first.")
    max_parallel: int = Field(4, ge=1, le=8, description="Tasks dispatched per wave.")
    tool_call_budget: int = Field(32, ge=1, le=64, description="Tool attempts allowed per run.")
    deadline_seconds: float = Field(10.0, gt=0, le=30, description="Wall-clock limit for the whole run.")


class TaskSpec(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {"id": "collect_inputs", "title": "Collect release inputs", "tool": "read_inventory", "depends_on": []},
                {"id": "verify", "title": "Verify checks", "tool": "verify_checks", "depends_on": ["collect_inputs"]},
            ]
        },
    )

    id: str = Field(min_length=2, max_length=40, pattern=TASK_ID_PATTERN)
    title: str = Field(
        min_length=1, max_length=120, description="Display text. Treated as data, never as instructions."
    )
    tool: str = Field(min_length=1, max_length=40, pattern=TOOL_PATTERN)
    depends_on: list[str] = Field(default_factory=list, max_length=8)

    @field_validator("title")
    @classmethod
    def no_control_characters(cls, value: str) -> str:
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("title must not contain control characters")
        return value.strip()

    @field_validator("depends_on")
    @classmethod
    def dependency_ids_are_well_formed(cls, value: list[str]) -> list[str]:
        import re

        for item in value:
            if not re.fullmatch(TASK_ID_PATTERN, item):
                raise ValueError("dependency ids must match the task id pattern")
        return value


class GraphProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tasks: list[TaskSpec] = Field(min_length=1, max_length=32)


class ValidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposal: GraphProposal
    limits: Limits = Field(default_factory=Limits)


class RunRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "tenant_id": "learning-lab",
                    "caller_id": "local-engineer",
                    "purpose": "Plan a release checklist",
                    "goal": "Prepare the release checklist for the billing service",
                    "planner": "fixture",
                    "template": "release_checklist",
                    "scenario": "transient_failure",
                    "correlation_id": "release-2026-12",
                    "limits": {
                        "max_tasks": 12,
                        "max_depth": 6,
                        "max_attempts": 2,
                        "max_parallel": 4,
                        "tool_call_budget": 32,
                        "deadline_seconds": 10,
                    },
                }
            ]
        },
    )

    tenant_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    caller_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    purpose: str = Field(min_length=1, max_length=200)
    goal: str = Field(min_length=1, max_length=500, description="Free text. Hashed and length-only in storage.")
    planner: Planner = "fixture"
    template: Template | None = "release_checklist"
    proposal: GraphProposal | None = None
    scenario: Scenario = "none"
    correlation_id: str | None = Field(default=None, pattern=r"^[\w.-]{1,64}$")
    limits: Limits = Field(default_factory=Limits)

    @model_validator(mode="after")
    def supplied_planner_needs_a_proposal(self) -> "RunRequest":
        if self.planner == "supplied" and self.proposal is None:
            raise ValueError("proposal is required when planner is supplied")
        return self

    def fingerprint(self) -> str:
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


class ValidationIssue(BaseModel):
    code: str = Field(examples=["GRAPH_CYCLE"])
    message: str
    task_id: str | None = None


class ValidationReport(BaseModel):
    valid: bool
    issues: list[ValidationIssue] = Field(default_factory=list)
    layers: list[list[str]] = Field(default_factory=list, description="Tasks grouped by earliest wave.")
    depth: int = 0
    edges: int = 0


class AttemptView(BaseModel):
    number: int
    outcome: Literal["succeeded", "transient", "timeout", "denied", "deadline", "unknown_outcome"]
    code: str | None = None
    backoff_ms: int = 0
    duration_ms: float = 0.0


class TaskView(BaseModel):
    id: str
    title: str
    tool: str
    depends_on: list[str]
    layer: int
    side_effect: str
    state: TaskState
    attempts: list[AttemptView] = Field(default_factory=list)
    output: str | None = None
    error_code: str | None = None


class TimelineEvent(BaseModel):
    step: int
    task_id: str | None = None
    from_state: str | None = None
    to_state: str
    note: str = ""


class AuditEvent(BaseModel):
    at: datetime
    actor: str
    action: str
    outcome: str
    policy_version: str = POLICY_VERSION


class RunRecord(BaseModel):
    id: str
    tenant_id: str
    caller_id: str
    idempotency_key: str
    purpose: str
    correlation_id: str | None
    planner: Planner
    template: str | None
    scenario: Scenario
    planner_version: str
    goal_sha256: str
    goal_chars: int
    request_fingerprint: str
    status: RunStatus
    limits: Limits
    tasks: list[TaskView] = Field(default_factory=list)
    layers: list[list[str]] = Field(default_factory=list)
    timeline: list[TimelineEvent] = Field(default_factory=list)
    audit: list[AuditEvent] = Field(default_factory=list)
    tool_calls: int = 0
    tool_call_budget: int
    policy_denials: int = 0
    latency_ms: float | None = None
    error: ErrorInfo | None = None
    trace_id: str
    policy_version: str = POLICY_VERSION
    contract_version: str = CONTRACT_VERSION
    created_at: datetime
    completed_at: datetime | None = None


class PlannerInfo(BaseModel):
    name: Planner
    configured: bool
    version: str
    description: str


class ToolInfo(BaseModel):
    name: str
    description: str
    min_role: Role
    side_effect: Literal["none", "internal", "external"]
    idempotent: bool
    duration_ms: int


class TemplateInfo(BaseModel):
    name: Template
    description: str
    proposal: GraphProposal


class TaxonomyEntry(BaseModel):
    category: str
    retryable: bool
    http_status: int
    meaning: str


ERROR_TAXONOMY: dict[str, tuple[bool, int, str]] = {
    "validation": (False, 422, "Request or proposal is malformed, out of bounds, or not a valid graph."),
    "authentication": (False, 401, "Missing or unknown API key."),
    "authorization": (False, 403, "Identity is valid but the action or tool is not permitted."),
    "not_found": (False, 404, "Run does not exist in the caller's tenant."),
    "conflict": (False, 409, "Idempotency key reused with a different payload, or run not cancellable."),
    "dependency_timeout": (True, 504, "A planner or remote dependency timed out before answering."),
    "dependency_unavailable": (True, 503, "A planner or remote dependency is unavailable or not configured."),
    "rate_limit": (True, 429, "Concurrency or upstream rate limit reached; retry later."),
    "unknown_remote_outcome": (
        False,
        409,
        "A side-effecting call was sent with no confirmed result. Reconcile before retrying.",
    ),
    "internal": (False, 500, "Unexpected local failure. Use the request_id to find server logs."),
}


def to_iso(value: datetime) -> str:
    return value.isoformat()


def as_dict(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")


CATEGORY_BY_CODE: dict[str, str] = {
    "VALIDATION_FAILED": "validation",
    "LIMIT_EXCEEDED": "validation",
    "GRAPH_INVALID": "validation",
    "GRAPH_CYCLE": "validation",
    "UNKNOWN_TOOL": "validation",
    "PLANNER_OUTPUT_INVALID": "validation",
    "AUTHENTICATION_REQUIRED": "authentication",
    "IDENTITY_MISMATCH": "authorization",
    "OPERATOR_REQUIRED": "authorization",
    "AUTHORIZATION_DENIED": "authorization",
    "POLICY_DENIED": "authorization",
    "RUN_NOT_FOUND": "not_found",
    "IDEMPOTENCY_CONFLICT": "conflict",
    "RUN_NOT_CANCELLABLE": "conflict",
    "DEPENDENCY_TIMEOUT": "dependency_timeout",
    "DEPENDENCY_UNAVAILABLE": "dependency_unavailable",
    "PLANNER_NOT_CONFIGURED": "dependency_unavailable",
    "DATABASE_UNAVAILABLE": "dependency_unavailable",
    "RATE_LIMIT": "rate_limit",
    "CAPACITY_EXHAUSTED": "rate_limit",
    "UNKNOWN_REMOTE_OUTCOME": "unknown_remote_outcome",
    "INTERNAL_FAILURE": "internal",
}


def category_for(code: str) -> str:
    return CATEGORY_BY_CODE.get(code, "internal")
