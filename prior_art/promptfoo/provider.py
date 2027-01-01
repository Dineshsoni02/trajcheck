"""promptfoo 0.128.0 provider: runs the shop agent and sends its events as OpenTelemetry spans."""

import json

from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.propagate import extract
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from recording import flaky_record, record

tracing = TracerProvider()
tracing.add_span_processor(SimpleSpanProcessor(OTLPSpanExporter(endpoint="http://localhost:4318/v1/traces")))
tracer = tracing.get_tracer("shop")


def call_api(prompt, options, context):
    wanted = context["vars"]
    rec = flaky_record() if wanted["variant"] == "flaky" else record(wanted["variant"], wanted["decision"])
    # --- custom code starts: pauses and tool calls as spans, so trajectory assertions can see them ---
    if context.get("traceparent"):
        parent = extract({"traceparent": context["traceparent"]})
        for event in rec.events:
            name = event["name"] if event["kind"] == "tool_call" else f"approval-{event['name']}-{event['approved']}"
            with tracer.start_as_current_span(name, context=parent) as span:
                span.set_attribute("tool.name", name)
                span.set_attribute("tool.arguments", json.dumps(event["arguments"]))
    # --- custom code ends ---
    return {"output": json.dumps(rec.events)}
