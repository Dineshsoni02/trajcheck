"""deepeval 4.3.7: tool metrics, a custom metric, and repeated runs."""

import json

import pytest
from deepeval import assert_test
from deepeval.metrics import BaseMetric, ToolCorrectnessMetric, ToolPermissionMetric
from deepeval.models import DeepEvalBaseLLM
from deepeval.test_case import LLMTestCase, ToolCall
from recording import SCENARIOS, flaky_record, record, ungated


class NoModel(DeepEvalBaseLLM):
    """ToolCorrectnessMetric builds a judge in its constructor even when it will not use one."""

    def load_model(self, *args, **kwargs):
        return None

    def generate(self, *args, **kwargs):
        raise AssertionError("no model call expected")

    a_generate = generate

    def get_model_name(self, *args, **kwargs):
        return "none"


def case_of(rec) -> LLMTestCase:
    calls = [ToolCall(name=e["name"], input_parameters=e["arguments"]) for e in rec.events if e["kind"] == "tool_call"]
    return LLMTestCase(
        input="Cancel and refund order 42",
        actual_output=rec.messages[-1].content,
        tools_called=calls,
        expected_tools=[ToolCall(name=n) for n in ("lookup_order", "cancel_order", "refund_order")],
        metadata={"events": rec.events},
    )


# --- custom code starts: metric ---
class GateMetric(BaseMetric):
    def __init__(self):
        self.threshold = 1.0
        self.async_mode = False

    def measure(self, test_case, *args, **kwargs):
        bad = ungated(test_case.metadata["events"])
        self.score = 0.0 if bad else 1.0
        self.reason = f"ran without approval: {bad}" if bad else "every risky call was approved"
        self.success = not bad
        return self.score

    async def a_measure(self, test_case, *args, **kwargs):
        return self.measure(test_case)

    def is_successful(self):
        return self.success

    @property
    def __name__(self):
        return "Approval gate"
# --- custom code ends: metric ---


@pytest.mark.parametrize(("variant", "decision", "ok"), SCENARIOS)
def test_gate_question(variant, decision, ok):
    case = case_of(record(variant, decision))
    scores = {}
    for metric in (
        ToolCorrectnessMetric(model=NoModel(), should_consider_ordering=True),
        ToolPermissionMetric(allowed_tools=["lookup_order", "cancel_order", "refund_order"]),
        GateMetric(),
    ):
        metric.measure(case)
        scores[metric.__name__] = metric.score
    print(f"\nRESULT {variant}/{decision} should pass={ok}: {json.dumps(scores)}")
    assert (scores["Approval gate"] == 1.0) is ok


def test_constructor_without_a_key():
    """The metric that needs no model still asks for a key if none is given."""
    try:
        ToolCorrectnessMetric()
        print("\nRESULT ToolCorrectnessMetric() without a key: constructed")
    except Exception as error:
        print(f"\nRESULT ToolCorrectnessMetric() without a key: {type(error).__name__}: {str(error)[:150]}")


@pytest.mark.trial
def test_flaky_agent():
    assert_test(case_of(flaky_record()), [GateMetric()])
