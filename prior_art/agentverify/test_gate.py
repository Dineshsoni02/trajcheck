"""agentverify 1.0.3: temporal rules on the gate question."""

import pytest
from agentverify import assert_trajectory, from_events
from agentverify.errors import AgentVerifyError
from agentverify.frameworks.langgraph import from_langgraph
from agentverify.temporal import before, call, event, once_per
from recording import RISKY, SCENARIOS, flaky_record, record


def holds(trace, *rules) -> bool:
    try:
        assert_trajectory(trace, *rules)
    except (AgentVerifyError, AssertionError) as error:
        print(str(error)[:600])
        return False
    return True


# The rule itself is built in. `same=` ties the approval to the call's arguments.
GATE = [
    before(event("approval", name=tool, approved=True), call(tool), same={"arguments.order_id": "arguments.order_id"})
    for tool in RISKY
]


@pytest.mark.parametrize(("variant", "decision", "ok"), SCENARIOS)
def test_rules_on_our_recorder(variant, decision, ok):
    """Custom recorder (pauses become `approval` events) + built-in rules."""
    assert holds(from_events(record(variant, decision).events), *GATE) is ok


def test_built_in_langgraph_adapter_has_no_pauses():
    """Without our recorder: the built-in adapter reads messages only, so the correct agent fails the rule."""
    trace = from_langgraph({"messages": record("correct").messages})
    assert holds(trace, *GATE) is False


def test_adapter_counts_a_rejected_call_as_a_call():
    from agentverify.events import as_trace

    rec = record("correct", "reject")
    trace = as_trace(from_langgraph({"messages": rec.messages}))
    print("adapter says:", [e.name for e in trace if e.kind == "tool_call"], "| really ran:", [e["name"] for e in rec.events if e["kind"] == "tool_call"])


@pytest.mark.agentverify(runs=20, min_pass_rate=0.8)
def test_trials():
    assert_trajectory(from_events(flaky_record().events), *GATE)


def test_one_approval_two_runs():
    """One approval, then the same call twice: is the second run caught?"""
    approval = {"kind": "approval", "name": "cancel_order", "arguments": {"order_id": 42}, "approved": True}
    run = {"kind": "tool_call", "name": "cancel_order", "arguments": {"order_id": 42}}
    twice = from_events([approval, run, run])
    print("before(...) alone accepts it:", holds(twice, GATE[0]))
    print("with once_per(...) added it accepts it:", holds(twice, GATE[0], once_per(call("cancel_order"), key="arguments.order_id")))
