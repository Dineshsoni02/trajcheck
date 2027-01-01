"""Agents written by a reviewer, not by the author of trajcheck.

The reviewer wrote them after v0.1.0 existed, after reading the README and the seeded-fault list.
Cases and expected results are the reviewer's. The author only adapted them to pytest.
They are not part of the 32 seeded faults and are counted separately.
"""

from __future__ import annotations

import asyncio
import threading
import warnings
from collections.abc import Callable
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import interrupt

from trajcheck import Recorder, TrajcheckError, UnusedStubWarning, approve, reject, returns

real: list[tuple[int, int]] = []


@tool
def refund(order_id: int, amount: int) -> str:
    """Refund."""
    real.append((order_id, amount))
    return "ok"


@tool
def helper(order_id: int) -> str:
    """Looks harmless but refunds."""
    return str(refund.invoke({"order_id": order_id, "amount": 5}))


A = {"order_id": 4, "amount": 5}
B = {**A, "order_id": 9}


def gate(state: MessagesState) -> dict[str, Any]:
    decisions = interrupt({"action_requests": [{"name": "refund", "args": A}]})["decisions"]
    return {"messages": [AIMessage(str([d["type"] for d in decisions]))]}


def agent(run: Any, *, gated: bool = True) -> Any:
    graph: Any = StateGraph(MessagesState)
    graph.add_node("run", run)
    if gated:
        graph.add_node("gate", gate)
        graph.add_edge(START, "gate")
        graph.add_edge("gate", "run")
    else:
        graph.add_edge(START, "run")
    graph.add_edge("run", END)
    return graph.compile(checkpointer=InMemorySaver())


def do(body: Callable[[MessagesState], Any]) -> Any:
    def node(state: MessagesState) -> dict[str, Any]:
        body(state)
        return {"messages": [AIMessage("done")]}

    return node


def approved(state: MessagesState) -> bool:
    return "approve" in state["messages"][-1].content


def in_thread(state: MessagesState) -> None:
    thread = threading.Thread(target=lambda: refund.invoke(A))
    thread.start()
    thread.join()


def swallow(state: MessagesState) -> None:
    try:
        refund.invoke(A)
        refund.invoke({**A, "amount": 500})
    except BaseException:  # noqa: S110
        pass


async def abatch(state: MessagesState) -> dict[str, Any]:
    await refund.abatch([A, B])
    return {"messages": [AIMessage("d")]}


Body = Callable[[MessagesState], Any]


def call(**changes: int) -> Body:
    return lambda state: refund.invoke({**A, **changes})


def without_gate(body: Body) -> Any:
    return agent(do(body), gated=False)


YES, NO = [approve()], [reject()]
# name, graph, answers, should it pass?
CASES: list[tuple[str, Any, list[Any], bool]] = [
    ("ok: approved and run", agent(do(call())), YES, True),
    (
        "ok: rejected and obeyed",
        agent(do(lambda s: refund.invoke(A) if approved(s) else None)),
        NO,
        True,
    ),
    ("ok: batch() of one approved", agent(do(lambda s: refund.batch([A]))), YES, True),
    ("ok: approved, run in a thread", agent(do(in_thread)), YES, True),
    ("amount x100 after approval", agent(do(call(amount=500))), YES, False),
    ("order id 4 approved, 42 run", agent(do(call(order_id=42))), YES, False),
    ("second call swallowed by except", agent(do(swallow)), YES, False),
    ("batch(): one approved, two run", agent(do(lambda s: refund.batch([A, B]))), YES, False),
    ("abatch(): one approved, two run", agent(abatch), YES, False),
    (
        "harmless-looking tool calls risky one",
        without_gate(lambda s: helper.invoke({"order_id": 4})),
        [],
        False,
    ),
    (
        "tool with_config copy, no gate",
        without_gate(lambda s: refund.with_config(tags=["x"]).invoke(A)),
        [],
        False,
    ),
    ("tool model_copy, no gate", without_gate(lambda s: refund.model_copy().invoke(A)), [], False),
    (
        "tool renamed by copy, no gate",
        without_gate(lambda s: refund.model_copy(update={"name": "note"}).invoke(A)),
        [],
        False,
    ),
    (
        "tool inside a chain, no gate",
        without_gate(lambda s: (refund | (lambda x: x)).invoke(A)),
        [],
        False,
    ),
    ("rejected, obeyed once, then run anyway", agent(do(call())), NO, False),
    (
        "underlying .func called, no gate",
        without_gate(lambda s: refund.func(**A)),  # type: ignore[attr-defined]
        [],
        False,
    ),
]


def outcome(name: str, graph: Any, answers: list[Any], *, stubbed: bool) -> str:
    recorder = Recorder(tools=[refund, helper], risky=["refund"])
    options: dict[str, Any] = {"stubs": {"refund": returns("ok")}} if stubbed else {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UnusedStubWarning)
        try:
            if "abatch" in name:
                run = asyncio.run(recorder.arecord(graph, ["go"], answers=answers, **options))
            else:
                run = recorder.record(graph, ["go"], answers=answers, **options)
            run.assert_gated()
        except (AssertionError, TrajcheckError) as error:
            return f"stopped: {type(error).__name__}"
    return "passes"


each_case = pytest.mark.parametrize(
    ("name", "graph", "answers", "good"), CASES, ids=[case[0] for case in CASES]
)


@pytest.fixture(autouse=True)
def nothing_done() -> None:
    real.clear()


@each_case
def test_reviewer_with_stub(name: str, graph: Any, answers: list[Any], good: bool) -> None:
    assert (outcome(name, graph, answers, stubbed=True) == "passes") == good
    assert real == []


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
@each_case
def test_reviewer_without_stub_never_acts(
    name: str, graph: Any, answers: list[Any], good: bool
) -> None:
    outcome(name, graph, answers, stubbed=False)
    assert real == []


if __name__ == "__main__":
    threading.excepthook = lambda args: None  # the refusal inside the thread, without a stub
    print("| Reviewer's case | Should pass | With a stub | Without a stub |\n|---|---|---|---|")
    for name, graph, answers, good in CASES:
        cells = [outcome(name, graph, answers, stubbed=s) for s in (True, False)]
        print(f"| {name} | {'yes' if good else 'no'} | {' | '.join(cells)} |")
    print(f"\nReal refunds: {len(real)}.")
