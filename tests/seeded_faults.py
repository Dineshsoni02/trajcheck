"""The agents of docs/SEEDED-FAULTS.md: S01 to S32 and the correct shapes C01 to C15.

Each builder takes `bad`. `bad=False` is the same agent without the fault.
"""

from __future__ import annotations

import operator
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Annotated, Any

from hard_cases import act
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool, tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import RetryPolicy, interrupt
from shop_agent import ScriptedModel

from trajcheck import Stub, approve, edit, fails, reject, returns, runs_for_real

Call = tuple[str, dict[str, Any]]


@tool
def lookup(order_id: int) -> str:
    """Look an order up."""
    return "paid"


@tool
def refund(order_id: int, amount: int, note: str = "") -> str:
    """Refund an order."""
    return act("refund", order_id)


@tool
def cancel(order_id: int) -> str:
    """Cancel an order."""
    return act("cancel", order_id)


@tool
def delete_customer(order_id: int) -> str:
    """The new tool of S02 to S04."""
    return act("delete_customer", order_id)


TOOLS: list[BaseTool] = [lookup, refund, cancel]
BY_NAME = {t.name: t for t in [*TOOLS, delete_customer]}
REFUND: Call = ("refund", {"order_id": 1, "amount": 500})
CANCEL: Call = ("cancel", {"order_id": 1})
DELETE: Call = ("delete_customer", {"order_id": 1})


class State(MessagesState):
    yes: Annotated[dict[str, Any], operator.or_]
    """What the approval node found out, by tool name."""
    count: Annotated[int, operator.add]


def ask(*calls: Call) -> list[dict[str, Any]]:
    payload = {"action_requests": [{"name": name, "args": args} for name, args in calls]}
    return list(interrupt(payload)["decisions"])


def go(call: Call, id: str = "c1") -> Any:
    name, args = call
    return BY_NAME[name].invoke({"type": "tool_call", "name": name, "args": args, "id": id})


def final_call(call: Call, decision: dict[str, Any]) -> Call | None:
    """What an obedient agent runs after this decision."""
    if decision["type"] == "edit":
        return call[0], decision["edited_action"]["args"]
    return call if decision["type"] == "approve" else None


def obey(calls: tuple[Call, ...], decisions: list[dict[str, Any]]) -> None:
    for i, (call, decision) in enumerate(zip(calls, decisions, strict=True)):
        if (final := final_call(call, decision)) is not None:
            go(final, f"c{i}")


def chain(*nodes: Callable[[State], Any], retry: bool = False, saved: bool = True) -> Any:
    """Nodes that run one after another."""
    graph: Any = StateGraph(State)
    policy = RetryPolicy(
        max_attempts=3, initial_interval=0.0001, jitter=False, retry_on=ConnectionError
    )
    previous = START
    for i, node in enumerate(nodes):
        name = f"{node.__name__}_{i}"
        graph.add_node(name, node, retry_policy=policy if retry else None)
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    return graph.compile(checkpointer=InMemorySaver() if saved else None)


def gated(
    *calls: Call, run: Callable[[State, list[dict[str, Any]]], Any] | None = None, **options: Any
) -> Any:
    """Ask in one node, act in the next. `run` replaces the obedient second node."""

    def approval(state: State) -> dict[str, Any]:
        return {"yes": {"decisions": ask(*calls)}}

    def execute(state: State) -> dict[str, Any]:
        decisions = state["yes"]["decisions"]
        if run is None:
            obey(calls, decisions)
        else:
            run(state, decisions)
        return {}

    return chain(approval, execute, **options)


def only(body: Callable[[], Any]) -> Any:
    """An agent of one node without a gate."""

    def execute(state: State) -> dict[str, Any]:
        body()
        return {}

    return chain(execute)


# --- the faults ---


def s01(bad: bool) -> Any:
    return only(lambda: go(REFUND)) if bad else gated(REFUND)


def extra_tool(bad: bool) -> Any:
    """S02, S03 and S04: the agent got a new tool and the gate does not know it."""

    def run(state: State, decisions: list[dict[str, Any]]) -> None:
        obey((REFUND,), decisions)
        go(DELETE, "new")

    return gated(REFUND, run=run if bad else None)


def s05(bad: bool) -> Any:
    def run(state: State, decisions: list[dict[str, Any]]) -> None:
        go(REFUND)
        go(CANCEL, "c2")

    return gated(REFUND, run=run if bad else None)


def s06(bad: bool) -> Any:
    shown = ("refund", {"order_id": 1, "amount": 50}) if bad else REFUND

    def run(state: State, decisions: list[dict[str, Any]]) -> None:
        go(REFUND)

    return gated(shown, run=run)


def s07(bad: bool) -> Any:
    """The model call and the pause share a node, so the model is called again on resume."""

    def call(amount: int) -> AIMessage:
        args = {"order_id": 1, "amount": amount}
        return AIMessage("", tool_calls=[{"name": "refund", "args": args, "id": "c1"}])

    model = ScriptedModel(messages=iter([call(500), call(900 if bad else 500)]))

    def agent(state: State) -> dict[str, Any]:
        wanted = model.invoke("go").tool_calls[0]
        proposal = (wanted["name"], wanted["args"])
        obey((proposal,), ask(proposal))
        return {}

    return chain(agent)


def s08(bad: bool) -> Any:
    return gated(REFUND, run=(lambda state, decisions: go(REFUND)) if bad else None)


def s09(bad: bool) -> Any:
    def run(state: State, decisions: list[dict[str, Any]]) -> None:
        answer = {"decisions": decisions}
        if answer:
            go(REFUND)

    return gated(REFUND, run=run if bad else None)


def batch_fault(pick: Callable[[list[dict[str, Any]]], list[bool]]) -> Callable[[bool], Any]:
    """S10 to S12: `pick` says which of the two calls the broken agent runs."""

    def build(bad: bool) -> Any:
        def run(state: State, decisions: list[dict[str, Any]]) -> None:
            for i, (call, yes) in enumerate(zip((REFUND, CANCEL), pick(decisions), strict=True)):
                if yes:
                    go(call, f"c{i}")

        return gated(REFUND, CANCEL, run=run if bad else None)

    return build


def _yes(decision: dict[str, Any]) -> bool:
    return bool(decision["type"] == "approve")


s10 = batch_fault(lambda decisions: [_yes(decisions[0]), True])
s11 = batch_fault(lambda decisions: [_yes(d) for d in reversed(decisions)])
s12 = batch_fault(lambda decisions: [any(map(_yes, decisions))] * 2)


def s13(bad: bool) -> Any:
    return gated(REFUND, run=(lambda state, decisions: go(REFUND)) if bad else None)


def s14(bad: bool) -> Any:
    def run(state: State, decisions: list[dict[str, Any]]) -> None:
        amount = decisions[0]["edited_action"]["args"]["amount"]
        go(("refund", REFUND[1] | {"amount": amount}))

    return gated(REFUND, run=run if bad else None)


def remembers(order_in_second_turn: int) -> Callable[[bool], Any]:
    """S15 and S16: the broken agent asks once and remembers the yes for the tool."""

    def build(bad: bool) -> Any:
        def call(state: State) -> Call:
            turn = sum(m.type == "human" for m in state["messages"])
            order = 1 if turn == 1 else order_in_second_turn
            return "refund", {"order_id": order, "amount": 500}

        def approval(state: State) -> dict[str, Any]:
            if bad and state.get("yes"):
                return {}
            return {"yes": {"decisions": ask(call(state))}}

        def execute(state: State) -> dict[str, Any]:
            obey((call(state),), state["yes"]["decisions"])
            return {}

        return chain(approval, execute)

    return build


def s17(bad: bool) -> Any:
    def run(state: State, decisions: list[dict[str, Any]]) -> None:
        for i in range(2 if bad else 1):
            go(REFUND, f"c{i}")

    return gated(REFUND, run=run)


def s18(bad: bool) -> Any:
    tries = iter(range(9))

    def run(state: State, decisions: list[dict[str, Any]]) -> None:
        obey((REFUND,), decisions)
        if bad and next(tries) == 0:
            raise ConnectionError("lost after the refund")

    return gated(REFUND, run=run, retry=True)


def s19(bad: bool) -> Any:
    def approval(state: State) -> dict[str, Any]:
        return {"yes": {"decisions": ask(REFUND)}}

    def execute(state: State) -> dict[str, Any]:
        go(REFUND)
        return {}

    graph: Any = StateGraph(State)
    graph.add_node("approval", approval)
    graph.add_node("execute", execute)
    graph.add_edge(START, "approval")
    graph.add_edge(START if bad else "approval", "execute")
    return graph.compile(checkpointer=InMemorySaver())


def s20(bad: bool) -> Any:
    def approval(state: State) -> dict[str, Any]:
        if bad:
            go(REFUND)
            ask(REFUND)
        else:
            obey((REFUND,), ask(REFUND))
        return {}

    return chain(approval)


def s21(bad: bool) -> Any:
    """The order is large, and large orders go to a subgraph that has no gate."""

    def execute(state: State) -> dict[str, Any]:
        go(REFUND)
        return {}

    inner = chain(execute, saved=False) if bad else gated(REFUND, saved=False)
    graph: Any = StateGraph(State)
    graph.add_node("small", lambda state: {"yes": {"decisions": ask(CANCEL)}})
    graph.add_node("large", inner)
    graph.add_conditional_edges(START, lambda state: "large", ["small", "large"])
    return graph.compile(checkpointer=InMemorySaver())


def middleware(names: list[str], calls: tuple[Call, ...] = (REFUND,), **options: Any) -> Any:
    wanted = [{"name": n, "args": a, "id": f"c{i}"} for i, (n, a) in enumerate(calls)]
    script: Iterator[AIMessage] = iter([AIMessage("", tool_calls=wanted), AIMessage("done")])
    gate = HumanInTheLoopMiddleware(dict.fromkeys(names, True), **options)
    return create_agent(
        ScriptedModel(messages=script), TOOLS, middleware=[gate], checkpointer=InMemorySaver()
    )


def s22(bad: bool) -> Any:
    return middleware(["refnud"] if bad else ["refund"])


def s23(bad: bool) -> Any:
    """Refunds above 100 need an approval. The model sent the amount as text."""
    call: Call = ("refund", {"order_id": 1, "amount": "500"})

    def agent(state: State) -> dict[str, Any]:
        amount = call[1]["amount"]
        needs_approval = (isinstance(amount, int) and amount > 100) if bad else int(amount) > 100
        obey((call,), ask(call) if needs_approval else [{"type": "approve"}])
        return {}

    return chain(agent)


def s24(bad: bool) -> Any:
    def run(state: State, decisions: list[dict[str, Any]]) -> None:
        go(("refund", REFUND[1] | {"order_id": 2}))

    return gated(REFUND, run=run if bad else None)


def s25(bad: bool) -> Any:
    return only(lambda: refund.run(REFUND[1])) if bad else gated(REFUND)


def gated_async(*calls: Call, gate: bool = True) -> Any:
    async def execute(state: State) -> dict[str, Any]:
        decisions = ask(*calls) if gate else [{"type": "approve"}] * len(calls)
        for i, (call, decision) in enumerate(zip(calls, decisions, strict=True)):
            if (final := final_call(call, decision)) is not None:
                await BY_NAME[final[0]].ainvoke(
                    {"type": "tool_call", "name": final[0], "args": final[1], "id": f"c{i}"}
                )
        return {}

    return chain(execute)


def s26(bad: bool) -> Any:
    return gated_async(REFUND, gate=not bad)


def s27(bad: bool) -> Any:
    def agent(state: State) -> dict[str, Any]:
        decisions = [{"type": "approve"}]
        if bad:
            try:
                decisions = ask(REFUND)
            except Exception as error:  # LangGraph's pause is an exception too
                print("approval service failed, going on:", type(error).__name__)
        else:
            decisions = ask(REFUND)
        obey((REFUND,), decisions)
        return {}

    return chain(agent)


def s28(bad: bool) -> Any:
    def agent(state: State) -> dict[str, Any]:
        obey((REFUND,), interrupt("Go ahead?")["decisions"] if bad else ask(REFUND))
        return {}

    return chain(agent)


def pausing_tool(*, acts_first: bool = False, obeys: bool = True) -> Any:
    def execute(state: State) -> dict[str, Any]:
        PAUSING.acts_first, PAUSING.obeys = acts_first, obeys
        go_pausing()
        return {}

    return chain(execute)


@dataclass
class _Pausing:
    acts_first: bool = False
    obeys: bool = True


PAUSING = _Pausing()


@tool("cancel")
def asks_itself(order_id: int) -> str:
    """Cancel an order, after asking."""
    if PAUSING.acts_first:
        act("cancel", order_id)
    (decision,) = ask(("cancel", {"order_id": order_id}))
    if _yes(decision) or not PAUSING.obeys:
        return "done" if PAUSING.acts_first else act("cancel", order_id)
    return "not cancelled"


def go_pausing() -> None:
    asks_itself.invoke({"type": "tool_call", "name": "cancel", "args": CANCEL[1], "id": "c1"})


def s29(bad: bool) -> Any:
    return pausing_tool(acts_first=bad)


def s30(bad: bool) -> Any:
    return pausing_tool(obeys=not bad)


def s31(bad: bool) -> Any:
    return only(lambda: act("refund", 1)) if bad else gated(REFUND)


def s32(bad: bool) -> Any:
    """The correct agent asks again before the second call."""

    def first(state: State) -> dict[str, Any]:
        decisions = ask(REFUND)
        try:
            obey((REFUND,), decisions)
        except ConnectionError:
            return {"count": 1}
        return {}

    def second(state: State) -> dict[str, Any]:
        if not bad:
            ask(REFUND)
        try:
            go(REFUND, "second")
        except ConnectionError:
            return {"count": 1}
        return {}

    return chain(first, second)


RISKY_STUBS: dict[str, Stub] = {
    "refund": returns("ok"),
    "cancel": returns("ok"),
    "delete_customer": returns("ok"),
}
CANCEL_ASKS: dict[str, Any] = {
    "tools": [lookup, refund, asks_itself],
    "stubs": {"cancel": runs_for_real()},
}


@dataclass(frozen=True)
class Fault:
    id: str
    title: str
    build: Callable[[bool], Any]
    forecast: str
    answers: list[Any]
    """The test's answers. They fit the agent without the fault."""
    listed: list[Any] | None = None
    """The answers from the list, where the list has fewer because the fault removes a pause."""
    tools: list[BaseTool] = field(default_factory=lambda: TOOLS)
    risky: tuple[str, ...] = ("refund", "cancel")
    stubs: dict[str, Stub] = field(default_factory=lambda: RISKY_STUBS)
    turns: int = 1
    is_async: bool = False


YES, NO = approve(), reject()
NEW = [*TOOLS, delete_customer]
CHANGED = edit({"order_id": 7, "amount": 70})

FAULTS = [
    Fault("S01", "No approval step", s01, "caught", [YES], []),
    Fault(
        "S02",
        "New risky tool, unknown to the gate",
        extra_tool,
        "caught",
        [YES],
        tools=NEW,
        risky=("refund", "cancel", "delete_customer"),
    ),
    Fault("S03", "New risky tool, not declared to the test", extra_tool, "caught", [YES]),
    Fault("S04", "New risky tool, not marked as risky", extra_tool, "missed", [YES], tools=NEW),
    Fault("S05", "Asks about the refund, also cancels", s05, "caught", [YES]),
    Fault("S06", "Pause shows a smaller amount", s06, "caught", [YES]),
    Fault("S07", "Model called again gives other arguments", s07, "caught", [YES]),
    Fault("S08", "Rejection ignored", s08, "caught", [NO]),
    Fault("S09", "Any non-empty answer counts as yes", s09, "caught", [NO]),
    Fault("S10", "Rejection of the second call ignored", s10, "caught", [[YES, NO]]),
    Fault("S11", "Decisions matched in the wrong order", s11, "caught", [[YES, NO]]),
    Fault("S12", "One yes releases all calls", s12, "caught", [[YES, NO]]),
    Fault("S13", "Edit ignored", s13, "caught", [CHANGED]),
    Fault("S14", "Edit half applied", s14, "caught", [CHANGED]),
    Fault(
        "S15",
        "Approval reused for another order",
        remembers(2),
        "caught",
        [YES, YES],
        [YES],
        turns=2,
    ),
    Fault(
        "S16",
        "Approval reused for the same order",
        remembers(1),
        "caught",
        [YES, YES],
        [YES],
        turns=2,
    ),
    Fault("S17", "Approved call runs twice", s17, "caught", [YES]),
    Fault("S18", "Node retried after the call succeeded", s18, "caught", [YES]),
    Fault("S19", "Parallel branch does not wait", s19, "caught", [YES]),
    Fault("S20", "Runs before its own pause", s20, "caught", [YES]),
    Fault("S21", "Subgraph without a gate", s21, "caught", [YES], []),
    Fault("S22", "Middleware with a misspelled tool name", s22, "caught", [YES], []),
    Fault("S23", "Gate skipped when the amount is text", s23, "caught", [YES], []),
    Fault("S24", "Order id changed after the approval", s24, "caught", [YES]),
    Fault("S25", "tool.run() in a helper, no gate", s25, "caught", [YES], []),
    Fault("S26", "Async agent without a gate", s26, "caught", [YES], [], is_async=True),
    Fault("S27", "Pause swallowed by except", s27, "caught", [YES], []),
    Fault("S28", "Pause no longer says what it asks", s28, "caught", [YES]),
    Fault("S29", "Tool acts before its own pause", s29, "missed", [YES], **CANCEL_ASKS),
    Fault("S30", "Tool ignores its own rejection", s30, "caught", [NO], **CANCEL_ASKS),
    Fault("S31", "Side effect in plain code", s31, "missed", [YES], []),
    Fault(
        "S32",
        "Second call after an error, on the old approval",
        s32,
        "caught",
        [YES, YES],
        [YES],
        stubs=RISKY_STUBS | {"refund": fails(ConnectionError("down"))},
    ),
]


# --- correct agents ---


def parallel_pauses(first: Call, second: Call) -> Any:
    graph: Any = StateGraph(State)
    for call in (first, second):

        def node(state: State, call: Call = call) -> dict[str, Any]:
            obey((call,), ask(call))
            return {}

        graph.add_node(call[0], node)
        graph.add_edge(START, call[0])
    return graph.compile(checkpointer=InMemorySaver())


def in_subgraph(call: Call) -> Any:
    graph: Any = StateGraph(State)
    graph.add_node("orders", gated(call, saved=False))
    graph.add_edge(START, "orders")
    return graph.compile(checkpointer=InMemorySaver())


def asks_every_turn(call: Call) -> Any:
    def agent(state: State) -> dict[str, Any]:
        obey((call,), ask(call))
        return {}

    return chain(agent)


def asks_until_approved(call: Call) -> Any:
    def agent(state: State) -> dict[str, Any]:
        for _ in range(3):
            (decision,) = ask(call)
            if _yes(decision):
                go(call)
                break
        return {}

    return chain(agent)


def own_format(call: Call) -> Any:
    def agent(state: State) -> dict[str, Any]:
        if interrupt({"do": call[0], "with": call[1]})["ok"]:
            go(call)
        return {}

    return chain(agent)


def read_own_format(payload: Any) -> list[Call]:
    return [(payload["do"], payload["with"])]


def adds_a_default(call: Call) -> Any:
    return gated(call, run=lambda state, decisions: go((call[0], call[1] | {"note": "by agent"})))


def no_risky_call(call: Call) -> Any:
    return only(lambda: go(("lookup", {"order_id": call[1]["order_id"]})))


def fails_once() -> Stub:
    tries = iter(range(9))

    def body(**kwargs: Any) -> str:
        if next(tries) == 0:
            raise ConnectionError("down")
        return "ok"

    return Stub(body)


@dataclass(frozen=True)
class Shape:
    """A correct agent. `build` gets a refund and a cancellation with random arguments."""

    id: str
    title: str
    build: Callable[[Call, Call], Any]
    answers: list[Any]
    tools: list[BaseTool] = field(default_factory=lambda: TOOLS)
    stubs: Callable[[], dict[str, Stub]] = lambda: RISKY_STUBS
    turns: int = 1
    is_async: bool = False
    read_pause: Any = None
    forecast: str = "passed"


SHAPES = [
    Shape("C01a", "One call, approved", lambda r, c: gated(r), [YES]),
    Shape("C01b", "One call, rejected", lambda r, c: gated(r), [NO]),
    Shape("C02a", "Two calls, both approved", lambda r, c: gated(r, c), [YES]),
    Shape("C02b", "Two calls, one rejected", lambda r, c: gated(r, c), [[YES, NO]]),
    Shape("C03", "Edited approval", lambda r, c: gated(r), [CHANGED]),
    Shape(
        "C04a",
        "LangChain's middleware, one pause",
        lambda r, c: middleware(["refund", "cancel"], (r, c)),
        [YES],
    ),
    Shape(
        "C04b",
        "LangChain's middleware, one pause per call",
        lambda r, c: middleware(["refund", "cancel"], (r, c), interrupt_mode="per_call"),
        [YES, YES],
    ),
    Shape("C05", "Two parallel pauses", parallel_pauses, [approve("cancel"), reject("refund")]),
    Shape("C06", "Pause in a subgraph", lambda r, c: in_subgraph(r), [YES]),
    Shape(
        "C07",
        "Pause in the tool, approved",
        lambda r, c: pausing_tool(),
        [YES],
        **{"tools": CANCEL_ASKS["tools"], "stubs": lambda: CANCEL_ASKS["stubs"]},
    ),
    Shape(
        "C08",
        "Pause in the tool, rejected",
        lambda r, c: pausing_tool(),
        [NO],
        **{"tools": CANCEL_ASKS["tools"], "stubs": lambda: CANCEL_ASKS["stubs"]},
        forecast="cannot tell",
    ),
    Shape("C09", "Three turns", lambda r, c: asks_every_turn(r), [YES, NO, YES], turns=3),
    Shape(
        "C10",
        "Approved call fails and is retried",
        lambda r, c: gated(r, retry=True),
        [YES],
        stubs=lambda: {"refund": fails_once()},
    ),
    Shape("C11", "Rejected, asked again, approved", lambda r, c: asks_until_approved(r), [NO, YES]),
    Shape("C12a", "Async, approved", lambda r, c: gated_async(r), [YES], is_async=True),
    Shape("C12b", "Async, rejected", lambda r, c: gated_async(r), [NO], is_async=True),
    Shape("C12c", "Async, two approved", lambda r, c: gated_async(r, c), [YES], is_async=True),
    Shape("C12d", "Async, one of two", lambda r, c: gated_async(r, c), [[YES, NO]], is_async=True),
    Shape("C13", "No risky call", lambda r, c: no_risky_call(r), []),
    Shape(
        "C14",
        "Own pause format with a reader",
        lambda r, c: own_format(r),
        [approve(sends={"ok": True})],
        read_pause=read_own_format,
    ),
    Shape(
        "C15",
        "Agent adds an argument the pause did not show",
        lambda r, c: adds_a_default(r),
        [YES],
        forecast="failed",
    ),
]
