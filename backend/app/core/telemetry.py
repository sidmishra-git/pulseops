"""Traces and metrics with OpenTelemetry, plus optional error tracking with Sentry.

Nothing is sent anywhere unless you set OTEL_EXPORTER_OTLP_ENDPOINT or SENTRY_DSN.
Trace ids are still created, so log lines from one request can be matched up.
"""

import sentry_sdk
from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from app.config import get_settings

_meter = metrics.get_meter("pulseops")

checks_total = _meter.create_counter("pulseops.checks", description="Health checks run")
check_duration = _meter.create_histogram("pulseops.check.duration", unit="ms")
queue_delay = _meter.create_histogram("pulseops.check.queue_delay", unit="s")
alerts_total = _meter.create_counter("pulseops.alerts", description="Alert delivery attempts")

_configured = False


def setup_telemetry(service_name: str) -> None:
    global _configured
    if _configured:
        return
    _configured = True

    settings = get_settings()
    resource = Resource.create({"service.name": service_name})
    tracer_provider = TracerProvider(resource=resource)
    readers = []
    if settings.otel_exporter_otlp_endpoint:
        # Both exporters read OTEL_EXPORTER_OTLP_ENDPOINT from the environment.
        tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        readers.append(PeriodicExportingMetricReader(OTLPMetricExporter()))
    trace.set_tracer_provider(tracer_provider)
    metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=readers))

    if settings.sentry_dsn:
        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.app_env,
            traces_sample_rate=0.0,
            # Send the error and the code location, not user data that may hold secrets.
            data_collection={
                "user_info": False,
                "cookies": {"mode": "off"},
                "url_query_params": {"mode": "off"},
                "http_bodies": [],
                "stack_frame_variables": False,
                "database_query_data": False,
                "queues": False,
            },
        )
