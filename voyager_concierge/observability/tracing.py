"""OpenTelemetry tracing setup for Voyager Concierge.

Supports exporting spans to any OTLP/HTTP collector (e.g., Google Cloud Trace,
Jaeger, Grafana Tempo) via `OTEL_EXPORTER_OTLP_ENDPOINT`, or keeping local
in-process tracing enabled without external dependencies.
"""

from __future__ import annotations

import logging
import os

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

from voyager_concierge.config import get_settings

logger = logging.getLogger("voyager_concierge.tracing")

_TRACING_INITIALIZED = False


def configure_tracing() -> trace.Tracer:
    """Initialize OpenTelemetry TracerProvider once and return the project tracer."""
    global _TRACING_INITIALIZED
    settings = get_settings()

    if settings.otel_tracing_enabled and not _TRACING_INITIALIZED:
        resource = Resource.create({"service.name": settings.otel_service_name})
        provider = TracerProvider(resource=resource)

        if settings.otel_exporter_otlp_endpoint:
            otlp_exporter = OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint)
            provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
            logger.info(
                "OpenTelemetry OTLP exporter configured",
                extra={"otlp_endpoint": settings.otel_exporter_otlp_endpoint},
            )
        elif os.getenv("OTEL_CONSOLE_EXPORT", "").lower() == "true":
            provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
            logger.info("OpenTelemetry console exporter enabled")

        trace.set_tracer_provider(provider)
        _TRACING_INITIALIZED = True

    return trace.get_tracer(settings.otel_service_name)


def get_tracer() -> trace.Tracer:
    """Return the configured OpenTelemetry tracer."""
    return configure_tracing()
