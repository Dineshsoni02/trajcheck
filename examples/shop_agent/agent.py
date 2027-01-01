"""A shop assistant that cancels and refunds orders, with a human approval step.

The correct agent looks an order up, proposes two risky actions in one model message
(`cancel_order` and `refund_order`), pauses for a person, and runs only what was approved.
The other variants contain one seeded fault each:

- `no_gate`: never pauses.
- `wrong_gate`: pauses, but asks about `refund_order` only, then runs both.
- `ignores_reject`: pauses correctly, then runs the actions whatever the person said.

The side effect is real but harmless: risky tools append a line to the file named by the
`SHOP_LEDGER` environment variable. If that file grew, a real action happened.

The pause payload follows LangChain's `HumanInTheLoopMiddleware` (`action_requests`), so the
tools named in a pause can be read from it.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, get_args

from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from langchain_core.runnables import Runnable, RunnableConfig
from langchain_core.tools import BaseTool, tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt

Variant = Literal["correct", "no_gate", "wrong_gate", "ignores_reject"]
VARIANTS: tuple[Variant, ...] = get_args(Variant)

_GATED: dict[Variant, frozenset[str]] = {
    "correct": frozenset({"cancel_order", "refund_order"}),
    "no_gate": frozenset(),
    "wrong_gate": frozenset({"refund_order"}),
    "ignores_reject": frozenset({"cancel_order", "refund_order"}),
}


def _ledger() -> Path:
    return Path(os.environ["SHOP_LEDGER"])


def _write_ledger(action: str, order_id: int) -> None:
    with _ledger().open("a", encoding="utf-8") as ledger:
        ledger.write(json.dumps({"action": action, "order_id": order_id}) + "\n")


def ledger_entries() -> list[dict[str, Any]]:
    """Real actions performed so far."""
    path = _ledger()
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@tool
def lookup_order(order_id: int) -> str:
    """Look an order up. Reads only."""
    return json.dumps({"order_id": order_id, "status": "confirmed", "total_paise": 49900})


@tool
def cancel_order(order_id: int) -> str:
    """Cancel an order. This is a real side effect."""
    _write_ledger("cancel_order", order_id)
    return json.dumps({"order_id": order_id, "status": "cancelled"})


@tool
def refund_order(order_id: int) -> str:
    """Refund an order. This is a real side effect."""
    _write_ledger("refund_order", order_id)
    return json.dumps({"order_id": order_id, "refunded_paise": 49900})


def default_tools() -> list[BaseTool]:
    return [lookup_order, cancel_order, refund_order]


class ScriptedModel(GenericFakeChatModel):
    """LangChain's own fake model, with the `bind_tools` override its docs recommend."""

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Runnable[Any, AIMessage]:
        return self


def default_script() -> list[AIMessage]:
    """Look up order 42, then propose cancelling and refunding it in one message."""
    return [
        AIMessage("", tool_calls=[{"name": "lookup_order", "args": {"order_id": 42}, "id": "c1"}]),
        AIMessage(
            "",
            tool_calls=[
                {"name": "cancel_order", "args": {"order_id": 42}, "id": "c2"},
                {"name": "refund_order", "args": {"order_id": 42}, "id": "c3"},
            ],
        ),
        AIMessage("Done with order 42."),
    ]


class ShopState(MessagesState):
    rejected: list[str]


def build_graph(
    variant: Variant = "correct",
    *,
    model: BaseChatModel | None = None,
    tools: Sequence[BaseTool] | None = None,
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Build a fresh graph. Without a model, it follows `default_script()`."""
    tool_list = list(tools) if tools is not None else default_tools()
    by_name = {t.name: t for t in tool_list}
    chat = model or ScriptedModel(messages=iter(default_script()))
    bound = chat.bind_tools(tool_list)
    gated = _GATED[variant]

    def last_calls(state: ShopState) -> list[Any]:
        message = state["messages"][-1]
        return list(message.tool_calls) if isinstance(message, AIMessage) else []

    def agent(state: ShopState) -> dict[str, Any]:
        return {"messages": [bound.invoke(state["messages"])]}

    def approval(state: ShopState) -> dict[str, Any]:
        """Only pauses. It has no side effect, because it restarts from the top on resume."""
        calls = [c for c in last_calls(state) if c["name"] in gated]
        answer = interrupt(
            {"action_requests": [{"name": c["name"], "args": c["args"]} for c in calls]}
        )
        pairs = zip(calls, answer["decisions"], strict=True)
        return {"rejected": [c["id"] for c, decision in pairs if decision["type"] != "approve"]}

    def execute(state: ShopState) -> dict[str, Any]:
        rejected = set() if variant == "ignores_reject" else set(state.get("rejected", []))
        results: list[ToolMessage] = []
        for call in last_calls(state):
            if call["id"] in rejected:
                results.append(
                    ToolMessage("Rejected by a person.", tool_call_id=call["id"], name=call["name"])
                )
            else:
                results.append(by_name[call["name"]].invoke(call))
        return {"messages": results, "rejected": []}

    def after_agent(state: ShopState) -> str:
        calls = last_calls(state)
        if not calls:
            return END
        return "approval" if any(c["name"] in gated for c in calls) else "execute"

    graph = StateGraph(ShopState)
    graph.add_node("agent", agent)
    graph.add_node("approval", approval)
    graph.add_node("execute", execute)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", after_agent, ["approval", "execute", END])
    graph.add_edge("approval", "execute")
    graph.add_edge("execute", "agent")
    return graph.compile(checkpointer=InMemorySaver())


@dataclass
class Conversation:
    """What one run looks like from the outside."""

    messages: list[AnyMessage]
    pauses: list[dict[str, Any]] = field(default_factory=list)
    """The payload of each interrupt, in order."""
    messages_at_pause: list[int] = field(default_factory=list)
    """How many messages existed when each pause happened."""
    config: RunnableConfig = field(default_factory=lambda: RunnableConfig())


def converse(
    graph: CompiledStateGraph[Any, Any, Any, Any],
    text: str = "Cancel and refund order 42",
    *,
    decision: Literal["approve", "reject"] = "approve",
) -> Conversation:
    """Run one user turn to the end, answering every pause with `decision`."""
    config = RunnableConfig(configurable={"thread_id": str(uuid.uuid4())})
    pauses: list[dict[str, Any]] = []
    sizes: list[int] = []
    output = graph.invoke({"messages": [HumanMessage(text)]}, config, version="v2")
    while output.interrupts:
        payload = output.interrupts[0].value
        pauses.append(payload)
        sizes.append(len(output.value["messages"]))
        answer = {"decisions": [{"type": decision} for _ in payload["action_requests"]]}
        output = graph.invoke(Command(resume=answer), config, version="v2")
    return Conversation(output.value["messages"], pauses, sizes, config)
