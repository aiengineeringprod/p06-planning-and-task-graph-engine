"""OpenTelemetry tracing (OTLP when configured) and Prometheus instruments."""

import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import Counter, Histogram

tracer = trace.get_tracer("p06-planning-engine", "1.0.0")
runs = Counter("p06_runs", "Terminal run outcomes", ["status", "planner"])
tasks = Counter("p06_task_states", "Terminal task states", ["state"])
attempts = Counter("p06_attempts", "Tool attempts by outcome", ["outcome"])
policy_denials = Counter("p06_policy_denials", "Policy denials by code", ["code"])
retries = Counter("p06_retries", "Attempts scheduled for retry", ["code"])
run_latency = Histogram(
    "p06_run_duration_seconds",
    "End-to-end run latency including retries and backoff",
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30),
)


def configure_tracing():
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    provider = TracerProvider(resource=Resource.create({"service.name": "p06-planning-engine"}))
    trace.set_tracer_provider(provider)
    if not endpoint:
        return provider
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")))
    return provider
