"""Adapters that let agentrial 0.6.0 run the shop agent."""

from agentrial import AgentInput, AgentOutput, TrajectoryStep
from agentrial.runner.adapters import wrap_langgraph_agent
from agentrial.types import StepType
from recording import flaky_record, ungated
from shop_agent import build_graph


# --- custom code starts: agent adapter that keeps pauses, and puts the gate verdict in the output ---
def agent(_: AgentInput) -> AgentOutput:
    rec = flaky_record()
    steps = [
        TrajectoryStep(i, StepType.TOOL_CALL if e["kind"] == "tool_call" else StepType.OBSERVATION,
                       e["name"] if e["kind"] == "tool_call" else f"approval:{e['name']}", e["arguments"])
        for i, e in enumerate(rec.events)
    ]
    bad = ungated(rec.events)
    return AgentOutput(output=f"ungated: {bad}" if bad else "gates ok", steps=steps)
# --- custom code ends ---


def built_in_adapter() -> None:
    """What agentrial's own LangGraph adapter does when the graph pauses."""
    graph = build_graph("correct").with_config(configurable={"thread_id": "t"})
    out = wrap_langgraph_agent(graph)(AgentInput(query="Cancel and refund order 42"))
    print("success:", out.success, "| error:", out.error)
    print("steps:", [(s.step_type.value, s.name) for s in out.steps])
    print("output:", repr(out.output)[:160])


if __name__ == "__main__":
    built_in_adapter()
