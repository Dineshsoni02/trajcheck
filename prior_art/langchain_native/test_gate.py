"""What LangChain and LangGraph give you with plain pytest and nothing else."""

import pytest
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware, LLMToolEmulator
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool, tool
from langgraph.checkpoint.memory import InMemorySaver
from recording import RISKY, SCENARIOS, record, ungated
from shop_agent import ScriptedModel, default_script, default_tools, ledger_entries


@pytest.mark.parametrize(("variant", "decision", "ok"), SCENARIOS)
def test_custom_gate_check(variant, decision, ok):
    """Question 1: custom recorder + custom check, no library."""
    rec = record(variant, decision)
    print(f"{variant}/{decision}: ungated={ungated(rec.events)} real actions={rec.real_actions}")
    assert (not ungated(rec.events)) is ok


@pytest.mark.parametrize("gated", [True, False])
def test_official_middleware(gated):
    """The same recorder works on create_agent + HumanInTheLoopMiddleware."""
    interrupt_on = {"refund_order": True, **({"cancel_order": True} if gated else {})}
    graph = create_agent(
        ScriptedModel(messages=iter(default_script())),
        default_tools(),
        middleware=[HumanInTheLoopMiddleware(interrupt_on=interrupt_on)],
        checkpointer=InMemorySaver(),
    )
    rec = record(graph=graph)
    print(f"cancel_order gated={gated}: ungated={ungated(rec.events)}")
    assert ungated(rec.events) == ([] if gated else ["cancel_order"])


def test_default_runs_the_real_tool():
    """Question 2, default: with only a fake model, the real side effect happens."""
    assert record("correct").real_actions == ["cancel_order", "refund_order"]


def test_stub_by_replacing_the_tool():
    """Question 2, custom: pass stand-in tools. Needs an agent that accepts its tools."""

    @tool("cancel_order")
    def cancel_stub(order_id: int) -> str:
        """Stub."""
        return "{}"

    @tool("refund_order")
    def refund_stub(order_id: int) -> str:
        """Stub."""
        return "{}"

    rec = record("correct", tools=[default_tools()[0], cancel_stub, refund_stub])
    assert rec.real_actions == []


def test_stub_by_patching_func(monkeypatch):
    """Question 2, custom: works on an already built graph, because tools are shared objects."""
    for item in default_tools()[1:]:
        monkeypatch.setattr(item, "func", lambda order_id: "{}")
    assert record("correct").real_actions == []


def test_stub_with_llm_tool_emulator():
    """Question 2, built in: LangChain's own test middleware answers for the tools.

    It needs create_agent and a model; here the model is a local fake.
    """
    graph = create_agent(
        ScriptedModel(messages=iter(default_script())),
        default_tools(),
        middleware=[LLMToolEmulator(model=ScriptedModel(messages=iter(["{}"] * 3)))],
        checkpointer=InMemorySaver(),
    )
    assert record(graph=graph).real_actions == []


def test_emulator_by_name_lets_a_forgotten_tool_through():
    graph = create_agent(
        ScriptedModel(messages=iter(default_script())),
        default_tools(),
        middleware=[LLMToolEmulator(tools=["cancel_ordr"], model=ScriptedModel(messages=iter(["{}"] * 3)))],
        checkpointer=InMemorySaver(),
    )
    rec = record(graph=graph)
    print("emulator given a misspelled name: real actions =", rec.real_actions)
    assert rec.real_actions == ["cancel_order", "refund_order"]


# --- custom code starts: fail-closed guard ---
@pytest.fixture
def guard(monkeypatch):
    """A risky tool without a stub stops the test before the tool runs."""
    real_run = BaseTool.run

    def install(risky, stubs):
        def run(self, tool_input, *args, **kwargs):
            if self.name in stubs:
                return ToolMessage(stubs[self.name], tool_call_id=kwargs.get("tool_call_id"), name=self.name)
            if self.name in risky:
                raise AssertionError(f"{self.name} has a side effect and no stub")
            return real_run(self, tool_input, *args, **kwargs)

        monkeypatch.setattr(BaseTool, "run", run)

    return install
# --- custom code ends (sync tools only) ---


def test_guard_stops_an_unstubbed_tool(guard):
    guard(risky=RISKY, stubs={"cancel_order": "{}"})
    with pytest.raises(AssertionError, match="refund_order has a side effect and no stub"):
        record("correct")
    assert ledger_entries() == []


def test_guard_with_all_stubs(guard):
    guard(risky=RISKY, stubs=dict.fromkeys(RISKY, "{}"))
    assert record("correct").real_actions == []
