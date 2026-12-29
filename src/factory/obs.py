"""Structured events, OpenTelemetry wiring and redaction (NFR-14).

Every business event is logged with an ``event`` name and flat, whitelisted properties so it lands in
Application Insights ``AppTraces.Properties``. Prompt bodies, raw messages and free text are never logged.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from opentelemetry import metrics, trace

from factory.config import get_settings

_LOG = logging.getLogger("factory")
_configured = False

# Values matching these patterns are masked even if a caller passes them by mistake.
_REDACT_PATTERNS = [
    re.compile(r"<\?xml|<Document", re.I),  # raw ISO messages
    re.compile(r"\b\d{7,}\b"),  # account-like numbers
    re.compile(r"\b[0-9a-f]{40,}\b", re.I),  # transaction-derived hashes
]
_ALLOWED_TYPES = (str, int, float, bool)
_MAX_LEN = 200


def _clean(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, list | tuple | set):
        return ",".join(str(_clean(v)) for v in list(value)[:20])
    if not isinstance(value, _ALLOWED_TYPES):
        value = str(value)
    if isinstance(value, str):
        for pat in _REDACT_PATTERNS:
            if pat.search(value):
                return "[redacted]"
        return value[:_MAX_LEN]
    return value


class _DropLibrarySpans:
    """Keeps billed telemetry to what an operator uses: requests, outgoing HTTP calls and the factory's own spans.

    Framework internals (ASGI send/receive) and Azure SDK spans repeat what request telemetry and the storage audit log
    already record. In a wave they were the largest part of the log cost. Only the sampled flag is cleared, so children
    of a dropped span are dropped as well and nothing in the program changes.
    """

    def on_start(self, span: Any, parent_context: Any = None) -> None:
        scope = getattr(span.instrumentation_scope, "name", "") or ""
        if scope.startswith(("azure.", "azure-")) or (span.kind is trace.SpanKind.INTERNAL and scope != "factory"):
            c = span.get_span_context()
            span._context = trace.SpanContext(c.trace_id, c.span_id, c.is_remote, trace.TraceFlags(trace.TraceFlags.DEFAULT), c.trace_state)

    def _on_ending(self, span: Any) -> None:
        return None

    def on_end(self, span: Any) -> None:
        return None

    def shutdown(self) -> None:
        return None

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return True


def configure(service_name: str) -> None:
    global _configured
    if _configured:
        return
    _configured = True
    import os

    os.environ.setdefault("OTEL_SERVICE_NAME", service_name)
    # The exporter's remote configuration lives on a public address that the network rules block on purpose.
    os.environ.setdefault("APPLICATIONINSIGHTS_CONTROLPLANE_DISABLED", "true")
    settings = get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    for noisy in ("azure.core.pipeline.policies.http_logging_policy", "azure.identity", "azure.monitor.opentelemetry", "httpx", "openai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    if settings.applicationinsights_connection_string:
        from azure.monitor.opentelemetry import configure_azure_monitor

        from factory.runtime import credential

        configure_azure_monitor(
            connection_string=settings.applicationinsights_connection_string,
            credential=credential(),
            logger_name="factory",
            resource_attributes={"service.name": service_name, "service.namespace": "migration-factory"},
            enable_live_metrics=False,
            span_processors=[_DropLibrarySpans()],
        )


def event(name: str, level: int = logging.INFO, **props: Any) -> None:
    """Emit a structured business event. Only scalar, redacted properties survive."""
    clean = {k: _clean(v) for k, v in props.items() if v is not None}
    clean["event"] = name
    _LOG.log(level, name, extra=clean)


tracer = trace.get_tracer("factory")
meter = metrics.get_meter("factory")
run_duration = meter.create_histogram("factory.run.duration", unit="s")
oracle_verdicts = meter.create_counter("factory.oracle.verdicts")
alerts_counter = meter.create_counter("factory.monitor.alerts")
detection_latency = meter.create_histogram("factory.monitor.detection_latency", unit="ms")
llm_tokens = meter.create_counter("factory.agent.tokens")
denials = meter.create_counter("factory.security.denied")
