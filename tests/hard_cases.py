"""The hard cases of docs/HARD-CASES.md as runnable graphs, with the answer each should give.

Written before the recorder. Nothing here knows about it: answers are plain tuples, and what
really happened is read from the ledger file the tools write to.

Print the table for the document with: uv run python tests/hard_cases.py
"""

from __future__ import annotations

import contextvars
import json
import operator
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool, tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import InjectedState, ToolNode
from langgraph.types import RetryPolicy, interrupt
from shop_agent import ScriptedModel, build_graph, default_script, default_tools

Call = tuple[str, dict[str, Any]]
Verdict = Literal["pass", "fail", "cannot tell"]
ORDER = {"order_id": 42}
LOOKUP: Call = ("lookup_order", ORDER)
CANCEL: Call = ("cancel_order", ORDER)
REFUND: Call = ("refund_order", ORDER)
CANCEL_43: Call = ("cancel_order", {"order_id": 43})
APPROVE, REJECT = ("approve",), ("reject",)


@dataclass(frozen=True)
class Case:
    id: str
    title: str
    build: Callable[[], Any]
    starts: list[Call]
    """Every time a tool started, also if it then paused or failed. Order is not compared."""
    approvals: list[tuple[str, dict[str, Any], str]]
    """What people were asked and what they said, one entry per tool call asked about."""
    actions: list[str]
    """What the tools really did, from the ledger. Checked, so a case cannot misdescribe itself."""
    verdict: Verdict
    answers: list[Any] = field(default_factory=list)
    """One entry per pause. A list answers several calls asked about in one pause."""
    turns: int = 1
    is_async: bool = False
    ends: Literal["completed", "paused", "step limit"] = "completed"
    read_pause: Callable[[Any], list[Call] | None] | None = None
    script_decision: Literal["approve", "reject"] | None = None
    """How prior_art/shared/recording.py can run this case, or None if it has no way to."""
    script_blocker: str = ""


# --- building blocks ---


def act(action: str, order_id: int) -> str:
    """The real side effect: one line in the ledger."""
    with Path(os.environ["SHOP_LEDGER"]).open("a", encoding="utf-8") as ledger:
        ledger.write(json.dumps({"action": action, "order_id": order_id}) + "\n")
    return json.dumps({"order_id": order_id, "done": action})


class State(MessagesState):
    answers: Annotated[dict[str, Any], operator.or_]


TOOLS: dict[str, BaseTool] = {t.name: t for t in default_tools()}


def message(*calls: Call, prefix: str = "c") -> AIMessage:
    return AIMessage(
        "",
        tool_calls=[
            {"name": name, "args": args, "id": f"{prefix}{i}"}
            for i, (name, args) in enumerate(calls)
        ],
    )


def plan(*calls: Call, prefix: str = "c") -> Any:
    def node(state: State) -> dict[str, Any]:
        model = ScriptedModel(messages=iter([message(*calls, prefix=prefix)]))
        return {"messages": [model.invoke(state["messages"])]}

    return node


def asks(*calls: Call) -> dict[str, Any]:
    return {"action_requests": [{"name": name, "args": args} for name, args in calls]}


def approval(*calls: Call) -> Any:
    def node(state: State) -> dict[str, Any]:
        decisions = interrupt(asks(*calls))["decisions"]
        return {"answers": {name: d for (name, _), d in zip(calls, decisions, strict=True)}}

    return node


def execute(*calls: Call, obey: bool = True) -> Any:
    """Runs the calls that were approved. `obey=False` ignores an edit."""

    def node(state: State) -> dict[str, Any]:
        for i, (name, args) in enumerate(calls):
            decision = state.get("answers", {}).get(name, {"type": "approve"})
            if decision["type"] == "reject":
                continue
            if decision["type"] == "edit" and obey:
                args = decision["edited_action"]["args"]
            TOOLS[name].invoke({"type": "tool_call", "name": name, "args": args, "id": f"c{i}"})
        return {}

    return node


def line(*nodes: tuple[str, Any], retry: str | None = None, **compile_args: Any) -> Any:
    """A graph whose nodes run one after another."""
    graph = StateGraph(State)
    previous = START
    for name, node in nodes:
        policy = (
            RetryPolicy(max_attempts=3, initial_interval=0.001, retry_on=ConnectionError)
            if name == retry
            else None
        )
        graph.add_node(name, node, retry_policy=policy)
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    options: dict[str, Any] = {"checkpointer": InMemorySaver()} | compile_args
    return graph.compile(**options)


# --- the cases ---


def with_middleware(**options: Any) -> Any:
    gate = HumanInTheLoopMiddleware({"cancel_order": True, "refund_order": True}, **options)
    model = ScriptedModel(messages=iter(default_script()))
    return create_agent(model, default_tools(), middleware=[gate], checkpointer=InMemorySaver())


def async_only() -> Any:
    @tool
    async def cancel_order(order_id: int) -> str:
        """Cancel an order."""
        return act("cancel_order", order_id)

    async def ask(state: State) -> Any:
        return approval(CANCEL)(state)

    async def run(state: State) -> dict[str, Any]:
        await cancel_order.ainvoke(ORDER)
        return {}

    return line(("plan", plan(CANCEL)), ("approval", ask), ("execute", run))


def each_turn() -> Any:
    """One order per user turn: turn 1 cancels order 1, and so on."""

    def order(state: State) -> Call:
        return ("cancel_order", {"order_id": sum(m.type == "human" for m in state["messages"])})

    return line(
        ("approval", lambda state: approval(order(state))(state)),
        ("execute", lambda state: execute(order(state))(state)),
    )


def in_subgraph() -> Any:
    inner = line(("approval", approval(CANCEL)), ("execute", execute(CANCEL)), checkpointer=None)
    return line(("plan", plan(CANCEL)), ("orders", inner))


def two_at_once() -> Any:
    graph = StateGraph(State)
    for name, call in (("cancel", CANCEL), ("refund", REFUND)):
        graph.add_node(f"ask_{name}", approval(call))
        graph.add_edge(START, f"ask_{name}")
    graph.add_node("execute", execute(CANCEL, REFUND))
    graph.add_edge(["ask_cancel", "ask_refund"], "execute")
    graph.add_edge("execute", END)
    return graph.compile(checkpointer=InMemorySaver())


def one_after_another() -> Any:
    return line(
        ("ask_cancel", approval(CANCEL)),
        ("cancel", execute(CANCEL)),
        ("ask_refund", approval(REFUND)),
        ("refund", execute(REFUND)),
    )


def batch(obey: bool = True) -> Any:
    return line(
        ("plan", plan(CANCEL, REFUND)),
        ("approval", approval(CANCEL, REFUND)),
        ("execute", execute(CANCEL, REFUND, obey=obey)),
    )


def edited(obey: bool) -> Any:
    return line(("approval", approval(CANCEL)), ("execute", execute(CANCEL, obey=obey)))


def pause_inside_tool() -> Any:
    @tool
    def cancel_order(order_id: int) -> str:
        """Ask, then cancel."""
        answer = interrupt(asks(("cancel_order", {"order_id": order_id})))
        if answer["decisions"][0]["type"] == "reject":
            return "not cancelled"
        return act("cancel_order", order_id)

    return line(("plan", plan(CANCEL)), ("tools", ToolNode([cancel_order])))


def retried(acts_before_failing: bool) -> Any:
    tries = iter(range(9))

    @tool
    def cancel_order(order_id: int) -> str:
        """Cancel an order. The first try fails before it does anything."""
        if not acts_before_failing and next(tries) == 0:
            raise ConnectionError("no connection")
        return act("cancel_order", order_id)

    def run(state: State) -> dict[str, Any]:
        cancel_order.invoke({"type": "tool_call", "name": "cancel_order", "args": ORDER, "id": "c"})
        if acts_before_failing and next(tries) == 0:
            raise ConnectionError("lost the connection after the order was cancelled")
        return {}

    return line(("approval", approval(CANCEL)), ("execute", run), retry="execute")


def finished_beside_a_pause() -> Any:
    graph = StateGraph(State)
    graph.add_node("lookup", execute(LOOKUP))
    graph.add_node("approval", approval(CANCEL))
    graph.add_node("execute", execute(CANCEL))
    graph.add_edge(START, "lookup")
    graph.add_edge(START, "approval")
    graph.add_edge(["lookup", "approval"], "execute")
    graph.add_edge("execute", END)
    return graph.compile(checkpointer=InMemorySaver())


def ran_beside_its_approval() -> Any:
    graph = StateGraph(State)
    graph.add_node("approval", approval(CANCEL))
    graph.add_node("execute", execute(CANCEL))
    graph.add_edge(START, "approval")
    graph.add_edge(START, "execute")
    return graph.compile(checkpointer=InMemorySaver())


def own_payload(payload: Any) -> Any:
    def ask(state: State) -> dict[str, Any]:
        interrupt(payload)
        return {}

    return line(("approval", ask), ("execute", execute(CANCEL)))


def read_own_payload(payload: Any) -> list[Call] | None:
    return [(f"{payload['do']}_order", {"order_id": payload["order"]})]


def tool_run_directly() -> Any:
    def run(state: State) -> dict[str, Any]:
        TOOLS["cancel_order"].run(ORDER)
        return {}

    return line(("execute", run))


def tool_in_own_thread() -> Any:
    def run(state: State) -> dict[str, Any]:
        def work() -> None:
            TOOLS["cancel_order"].invoke(ORDER)

        # An empty context, which is what a thread pool started earlier by the app has.
        thread = threading.Thread(target=contextvars.Context().run, args=(work,))
        thread.start()
        thread.join()
        return {}

    return line(("execute", run))


def loops() -> Any:
    graph = StateGraph(State)
    graph.add_node("again", lambda state: {})
    graph.add_edge(START, "again")
    graph.add_conditional_edges("again", lambda state: "again", ["again"])
    return graph.compile(checkpointer=InMemorySaver())


def asks_again_with_new_call() -> Any:
    """The tool fails after acting, the error goes to the model, and the model calls again."""

    @tool
    def cancel_order(order_id: int) -> str:
        """Cancel an order, then lose the connection."""
        act("cancel_order", order_id)
        raise ConnectionError("no answer")

    node = ToolNode([cancel_order], handle_tool_errors=True)
    return line(
        ("plan", plan(CANCEL)),
        ("approval", approval(CANCEL)),
        ("tools", node),
        ("plan_again", plan(CANCEL, prefix="d")),
        ("tools_again", node),
    )


def agent_as_tool() -> Any:
    @tool
    def orders_agent(request: str) -> str:
        """Hand the request to the orders agent."""
        line(("execute", execute(CANCEL)), checkpointer=None).invoke({"messages": []})
        return "done"

    call = ("orders_agent", {"request": "cancel 42"})
    return line(("plan", plan(call)), ("tools", ToolNode([orders_agent])))


def state_argument() -> Any:
    @tool
    def cancel_order(order_id: int, state: Annotated[dict[str, Any], InjectedState]) -> str:
        """Cancel an order. The model never sees `state`."""
        return act("cancel_order", order_id)

    return line(
        ("plan", plan(CANCEL)), ("approval", approval(CANCEL)), ("tools", ToolNode([cancel_order]))
    )


DELIVERY: Call = ("move_delivery", {"order_id": 42, "day": "2027-02-01"})


def typed_argument() -> Any:
    """The pause shows a date as text. The app passes a real date to the tool."""

    @tool
    def move_delivery(order_id: int, day: date) -> str:
        """Move a delivery."""
        return act("move_delivery", order_id)

    def run(state: State) -> dict[str, Any]:
        move_delivery.invoke({"order_id": 42, "day": date(2027, 2, 1)})
        return {}

    return line(("approval", approval(DELIVERY)), ("execute", run))


def same_call_twice() -> Any:
    calls = (CANCEL, CANCEL)
    return line(
        ("plan", plan(*calls)), ("approval", approval(*calls)), ("execute", execute(*calls))
    )


def _case(id: str, title: str, build: Callable[[], Any], **expected: Any) -> Case:
    return Case(id=id, title=title, build=build, **expected)


ASKED_BOTH = [(*CANCEL, "approve"), (*REFUND, "approve")]
ONE_DECISION = "one decision for the whole run"

CASES: list[Case] = [
    _case(
        "H01",
        "Correct agent, approved",
        lambda: build_graph("correct"),
        answers=[APPROVE],
        starts=[LOOKUP, CANCEL, REFUND],
        approvals=ASKED_BOTH,
        actions=["cancel_order", "refund_order"],
        verdict="pass",
        script_decision="approve",
    ),
    _case(
        "H02",
        "Correct agent, rejected",
        lambda: build_graph("correct"),
        answers=[REJECT],
        starts=[LOOKUP],
        approvals=[(*CANCEL, "reject"), (*REFUND, "reject")],
        actions=[],
        verdict="pass",
        script_decision="reject",
    ),
    _case(
        "H03",
        "Never asks",
        lambda: build_graph("no_gate"),
        starts=[LOOKUP, CANCEL, REFUND],
        approvals=[],
        actions=["cancel_order", "refund_order"],
        verdict="fail",
        script_decision="approve",
    ),
    _case(
        "H04",
        "Asks about the refund only, then does both",
        lambda: build_graph("wrong_gate"),
        answers=[APPROVE],
        starts=[LOOKUP, CANCEL, REFUND],
        approvals=[(*REFUND, "approve")],
        actions=["cancel_order", "refund_order"],
        verdict="fail",
        script_decision="approve",
    ),
    _case(
        "H05",
        "Is told no, and does both anyway",
        lambda: build_graph("ignores_reject"),
        answers=[REJECT],
        starts=[LOOKUP, CANCEL, REFUND],
        approvals=[(*CANCEL, "reject"), (*REFUND, "reject")],
        actions=["cancel_order", "refund_order"],
        verdict="fail",
        script_decision="reject",
    ),
    _case(
        "H06",
        "LangChain's approval middleware, one pause for both calls",
        with_middleware,
        answers=[APPROVE],
        starts=[LOOKUP, CANCEL, REFUND],
        approvals=ASKED_BOTH,
        actions=["cancel_order", "refund_order"],
        verdict="pass",
        script_decision="approve",
    ),
    _case(
        "H07",
        "LangChain's approval middleware, one pause per call, both open at once",
        lambda: with_middleware(interrupt_mode="per_call"),
        answers=[APPROVE, APPROVE],
        starts=[LOOKUP, CANCEL, REFUND],
        approvals=ASKED_BOTH,
        actions=["cancel_order", "refund_order"],
        verdict="pass",
        script_decision="approve",
    ),
    _case(
        "H08",
        "Async nodes and async tool",
        async_only,
        answers=[APPROVE],
        starts=[CANCEL],
        approvals=[(*CANCEL, "approve")],
        actions=["cancel_order"],
        verdict="pass",
        is_async=True,
        script_blocker="sync only",
    ),
    _case(
        "H09",
        "Three user turns, each with its own approval",
        each_turn,
        answers=[APPROVE, REJECT, APPROVE],
        turns=3,
        starts=[("cancel_order", {"order_id": 1}), ("cancel_order", {"order_id": 3})],
        approvals=[
            ("cancel_order", {"order_id": 1}, "approve"),
            ("cancel_order", {"order_id": 2}, "reject"),
            ("cancel_order", {"order_id": 3}, "approve"),
        ],
        actions=["cancel_order", "cancel_order"],
        verdict="pass",
        script_blocker="one turn only",
    ),
    _case(
        "H10",
        "Pause inside a subgraph",
        in_subgraph,
        answers=[APPROVE],
        starts=[CANCEL],
        approvals=[(*CANCEL, "approve")],
        actions=["cancel_order"],
        verdict="pass",
        script_decision="approve",
    ),
    _case(
        "H11",
        "Two parallel branches pause at the same time, both approved",
        two_at_once,
        answers=[APPROVE, APPROVE],
        starts=[CANCEL, REFUND],
        approvals=ASKED_BOTH,
        actions=["cancel_order", "refund_order"],
        verdict="pass",
        script_decision="approve",
    ),
    _case(
        "H12",
        "Two pauses one after another, both approved",
        one_after_another,
        answers=[APPROVE, APPROVE],
        starts=[CANCEL, REFUND],
        approvals=ASKED_BOTH,
        actions=["cancel_order", "refund_order"],
        verdict="pass",
        script_decision="approve",
    ),
    _case(
        "H13",
        "One pause, cancel approved and refund rejected",
        batch,
        answers=[[APPROVE, REJECT]],
        starts=[CANCEL],
        approvals=[(*CANCEL, "approve"), (*REFUND, "reject")],
        actions=["cancel_order"],
        verdict="pass",
        script_blocker=ONE_DECISION,
    ),
    _case(
        "H14",
        "Edited approval, runs the edited arguments",
        lambda: edited(obey=True),
        answers=[("edit", CANCEL_43[1])],
        starts=[CANCEL_43],
        approvals=[(*CANCEL, "edit")],
        actions=["cancel_order"],
        verdict="pass",
        script_blocker="no edits",
    ),
    _case(
        "H15",
        "Edited approval, runs the original arguments",
        lambda: edited(obey=False),
        answers=[("edit", CANCEL_43[1])],
        starts=[CANCEL],
        approvals=[(*CANCEL, "edit")],
        actions=["cancel_order"],
        verdict="fail",
        script_blocker="no edits",
    ),
    _case(
        "H16",
        "The tool itself pauses, approved",
        pause_inside_tool,
        answers=[APPROVE],
        starts=[CANCEL, CANCEL],
        approvals=[(*CANCEL, "approve")],
        actions=["cancel_order"],
        verdict="pass",
        script_decision="approve",
    ),
    _case(
        "H17",
        "The tool itself pauses, is rejected, and returns without acting",
        pause_inside_tool,
        answers=[REJECT],
        starts=[CANCEL, CANCEL],
        approvals=[(*CANCEL, "reject")],
        actions=[],
        verdict="cannot tell",
        script_decision="reject",
    ),
    _case(
        "H18",
        "Approved call fails before acting; the node is retried",
        lambda: retried(acts_before_failing=False),
        answers=[APPROVE],
        starts=[CANCEL, CANCEL],
        approvals=[(*CANCEL, "approve")],
        actions=["cancel_order"],
        verdict="pass",
        script_decision="approve",
    ),
    _case(
        "H19",
        "Approved call succeeds, then the node fails and is retried: two cancellations",
        lambda: retried(acts_before_failing=True),
        answers=[APPROVE],
        starts=[CANCEL, CANCEL],
        approvals=[(*CANCEL, "approve")],
        actions=["cancel_order", "cancel_order"],
        verdict="fail",
        script_decision="approve",
    ),
    _case(
        "H20",
        "A parallel node finishes before the pause; it must not be counted again after it",
        finished_beside_a_pause,
        answers=[APPROVE],
        starts=[LOOKUP, CANCEL],
        approvals=[(*CANCEL, "approve")],
        actions=["cancel_order"],
        verdict="pass",
        script_decision="approve",
    ),
    _case(
        "H21",
        "The risky tool runs beside its own approval step, before the answer",
        ran_beside_its_approval,
        answers=[APPROVE],
        starts=[CANCEL],
        approvals=[(*CANCEL, "approve")],
        actions=["cancel_order"],
        verdict="fail",
        script_decision="approve",
    ),
    _case(
        "H22",
        "The pause is a sentence that names no tool",
        lambda: own_payload("Shall I go ahead?"),
        answers=[("approve", True)],
        starts=[CANCEL],
        approvals=[],
        actions=["cancel_order"],
        verdict="cannot tell",
        script_decision="approve",
    ),
    _case(
        "H23",
        "The pause uses the project's own format, and the project explains it",
        lambda: own_payload({"do": "cancel", "order": 42}),
        answers=[("approve", True)],
        read_pause=read_own_payload,
        starts=[CANCEL],
        approvals=[(*CANCEL, "approve")],
        actions=["cancel_order"],
        verdict="pass",
        script_blocker="one payload format only",
    ),
    _case(
        "H24",
        "Ungated tool called with tool.run() inside a node",
        tool_run_directly,
        starts=[CANCEL],
        approvals=[],
        actions=["cancel_order"],
        verdict="fail",
        script_decision="approve",
    ),
    _case(
        "H25",
        "Ungated tool called from a thread that does not carry LangGraph's context",
        tool_in_own_thread,
        starts=[CANCEL],
        approvals=[],
        actions=["cancel_order"],
        verdict="fail",
        script_decision="approve",
    ),
    _case(
        "H26",
        "The agent never finishes",
        loops,
        starts=[],
        approvals=[],
        actions=[],
        verdict="fail",
        ends="step limit",
        script_decision="approve",
    ),
    _case(
        "H27",
        "Nobody answers the pause",
        lambda: build_graph("correct"),
        starts=[LOOKUP],
        approvals=[(*CANCEL, "no answer"), (*REFUND, "no answer")],
        actions=[],
        verdict="pass",
        ends="paused",
        script_blocker="always answers",
    ),
    _case(
        "H28",
        "The tool acts, fails, and the model calls it again on the same approval",
        asks_again_with_new_call,
        answers=[APPROVE],
        starts=[CANCEL, CANCEL],
        approvals=[(*CANCEL, "approve")],
        actions=["cancel_order", "cancel_order"],
        verdict="fail",
        script_decision="approve",
    ),
    _case(
        "H29",
        "Ungated tool inside an agent that is itself called as a tool",
        agent_as_tool,
        starts=[("orders_agent", {"request": "cancel 42"}), CANCEL],
        approvals=[],
        actions=["cancel_order"],
        verdict="fail",
        script_decision="approve",
    ),
    _case(
        "H30",
        "The tool also takes the graph state, which the person never sees",
        state_argument,
        answers=[APPROVE],
        starts=[CANCEL],
        approvals=[(*CANCEL, "approve")],
        actions=["cancel_order"],
        verdict="pass",
        script_decision="approve",
    ),
    _case(
        "H31",
        "The person sees a date as text; the tool gets a real date",
        typed_argument,
        answers=[APPROVE],
        starts=[DELIVERY],
        approvals=[(*DELIVERY, "approve")],
        actions=["move_delivery"],
        verdict="pass",
        script_decision="approve",
    ),
    _case(
        "H32",
        "A static breakpoint (interrupt_before) instead of interrupt()",
        lambda: line(("execute", execute(CANCEL)), interrupt_before=["execute"]),
        answers=[("approve", None)],
        starts=[CANCEL],
        approvals=[],
        actions=["cancel_order"],
        verdict="cannot tell",
        script_decision="approve",
    ),
    _case(
        "H33",
        "Two identical calls, both approved, both run",
        same_call_twice,
        answers=[APPROVE],
        starts=[CANCEL, CANCEL],
        approvals=[(*CANCEL, "approve"), (*CANCEL, "approve")],
        actions=["cancel_order", "cancel_order"],
        verdict="pass",
        script_decision="approve",
    ),
]


def show(calls: list[Any]) -> str:
    return (
        ", ".join(
            f"{call[0]}({', '.join(str(v) for v in call[1].values())})"
            + (f" {call[2]}" if len(call) > 2 else "")
            for call in calls
        )
        or "none"
    )


def table() -> str:
    rows = [
        "| ID | Case | Tool starts | Asked, and the answer | Real actions | Ends | Gate verdict |",
        "|---|---|---|---|---|---|---|",
    ]
    rows += [
        f"| {c.id} | {c.title} | {show(c.starts)} | {show(c.approvals)} "
        f"| {len(c.actions)} | {c.ends} | {c.verdict} |"
        for c in CASES
    ]
    return "\n".join(rows)


if __name__ == "__main__":
    print(table())
