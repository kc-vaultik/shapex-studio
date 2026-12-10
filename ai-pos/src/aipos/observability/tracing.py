"""OpenTelemetry traces. GenAI conventions are Development status.

Phoenix is the intended OTLP backend. A file exporter always runs so a blocked
image pull cannot drop traces. See DECISIONS.md.
"""

import json
from pathlib import Path
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

_CONFIGURED = False
MEMORY = InMemorySpanExporter()


class FileSpanExporter(SpanExporter):
    def __init__(self, path: str) -> None:
        self.path = Path(path)

    def export(self, spans: Any) -> SpanExportResult:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            for span in spans:
                ctx = span.context
                handle.write(
                    json.dumps(
                        {
                            "name": span.name,
                            "trace_id": format(ctx.trace_id, "032x"),
                            "span_id": format(ctx.span_id, "016x"),
                            "attributes": {
                                key: _attr(value) for key, value in (span.attributes or {}).items()
                            },
                        }
                    )
                    + "\n"
                )
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None


class BestEffortExporter(SpanExporter):
    """OTLP failures are recorded and swallowed. The file exporter still keeps the span."""

    def __init__(self, inner: SpanExporter) -> None:
        self.inner = inner
        self.failures = 0

    def export(self, spans: Any) -> SpanExportResult:
        try:
            return self.inner.export(spans)
        except Exception:
            self.failures += 1
            return SpanExportResult.FAILURE

    def shutdown(self) -> None:
        try:
            self.inner.shutdown()
        except Exception:
            return None


def _attr(value: Any) -> Any:
    if isinstance(value, tuple):
        return list(value)
    return value


def configure_tracing(trace_file: str, otlp_endpoint: str | None) -> InMemorySpanExporter:
    global _CONFIGURED
    if _CONFIGURED:
        return MEMORY
    provider = TracerProvider(resource=Resource.create({"service.name": "aipos"}))
    provider.add_span_processor(SimpleSpanProcessor(MEMORY))
    provider.add_span_processor(SimpleSpanProcessor(FileSpanExporter(trace_file)))
    if otlp_endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(
            SimpleSpanProcessor(BestEffortExporter(OTLPSpanExporter(endpoint=otlp_endpoint)))
        )
    trace.set_tracer_provider(provider)
    _CONFIGURED = True
    return MEMORY


def get_tracer() -> trace.Tracer:
    return trace.get_tracer("aipos", "0.1.0")
