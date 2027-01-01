"""Stubs fail closed: no risky tool body runs by accident, whatever way it is called."""

import asyncio
import contextlib
import threading
from collections.abc import Callable
from typing import Annotated, Any

import pytest
from hard_cases import CANCEL, ORDER, TOOLS, State, act, execute, line, plan, tool_in_own_thread
from langchain_core.tools import BaseTool, StructuredTool, Tool, tool
from langgraph.prebuilt import InjectedState, ToolNode
from shop_agent import ledger_entries

from trajcheck import (
    Recorder,
    Stub,
    TrajcheckError,
    UnstubbedToolError,
    UnusedStubWarning,
    calls,
    fails,
    returns,
    runs_for_real,
)

cancel_order: Any = TOOLS["cancel_order"]
CALL = {"type": "tool_call", "name": "cancel_order", "args": ORDER, "id": "c0"}


@pytest.fixture
def recorder() -> Recorder:
    return Recorder(TOOLS.values(), ["cancel_order", "refund_order"])


def node(body: Callable[[], Any]) -> Any:
    def run(state: State) -> dict[str, Any]:
        body()
        return {}

    return line(("plan", plan(CANCEL)), ("n", run))


def async_node(body: Callable[[], Any]) -> Any:
    async def run(state: State) -> dict[str, Any]:
        await body()
        return {}

    return line(("plan", plan(CANCEL)), ("n", run))


SYNC_WAYS: dict[str, Callable[[], Any]] = {
    "invoke with arguments": lambda: node(lambda: cancel_order.invoke(ORDER)),
    "invoke with a tool call": lambda: node(lambda: cancel_order.invoke(CALL)),
    "run": lambda: node(lambda: cancel_order.run(ORDER)),
    "batch": lambda: node(lambda: cancel_order.batch([ORDER])),
    "callbacks removed": lambda: node(lambda: cancel_order.invoke(ORDER, {"callbacks": []})),
    "func": lambda: node(lambda: cancel_order.func(42)),
    "ToolNode": lambda: line(("plan", plan(CANCEL)), ("tools", ToolNode([cancel_order]))),
    "ToolNode that hides errors": lambda: line(
        ("plan", plan(CANCEL)), ("tools", ToolNode([cancel_order], handle_tool_errors=True))
    ),
    "own thread": tool_in_own_thread,
}
ASYNC_WAYS: dict[str, Callable[[], Any]] = {
    "ainvoke": lambda: async_node(lambda: cancel_order.ainvoke(ORDER)),
    "arun": lambda: async_node(lambda: cancel_order.arun(ORDER)),
    "abatch": lambda: async_node(lambda: cancel_order.abatch([ORDER])),
    "ToolNode": SYNC_WAYS["ToolNode"],
    "ToolNode that hides errors": SYNC_WAYS["ToolNode that hides errors"],
}


@pytest.mark.parametrize("way", SYNC_WAYS)
@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_T_STB_01_unstubbed_tool_never_runs(recorder: Recorder, way: str) -> None:
    with pytest.raises(UnstubbedToolError, match="cancel_order"):
        recorder.record(SYNC_WAYS[way](), ["go"])
    assert ledger_entries() == []


@pytest.mark.parametrize("way", ASYNC_WAYS)
def test_T_STB_01_unstubbed_tool_never_runs_async(recorder: Recorder, way: str) -> None:
    with pytest.raises(UnstubbedToolError, match="cancel_order"):
        asyncio.run(recorder.arecord(ASYNC_WAYS[way](), ["go"]))
    assert ledger_entries() == []


def test_T_STB_01_tool_with_only_an_async_body() -> None:
    @tool
    async def cancel_order(order_id: int) -> str:
        """Cancel an order."""
        return act("cancel_order", order_id)

    recorder = Recorder([cancel_order], ["cancel_order"])
    for body in (
        lambda: cancel_order.ainvoke(ORDER),
        lambda: cancel_order.coroutine(42),  # type: ignore[attr-defined]
    ):
        with pytest.raises(UnstubbedToolError):
            asyncio.run(recorder.arecord(async_node(body), ["go"]))
    assert ledger_entries() == []


def test_T_STB_01_error_survives_an_agent_that_swallows_it(recorder: Recorder) -> None:
    def careless() -> None:
        with contextlib.suppress(Exception):  # the bug under test
            cancel_order.invoke(ORDER)

    with pytest.raises(UnstubbedToolError):
        recorder.record(node(careless), ["go"])
    assert ledger_entries() == []


def test_T_STB_01_undeclared_tool_never_runs() -> None:
    recorder = Recorder([TOOLS["lookup_order"]], [])
    with pytest.raises(TrajcheckError, match=r"'cancel_order', which is not in .*`tools`"):
        recorder.record(node(lambda: cancel_order.invoke(ORDER)), ["go"])
    assert ledger_entries() == []


def test_known_gap_plain_function_is_not_guarded(recorder: Recorder) -> None:
    """Documented limit: code that is not called as a LangChain tool cannot be seen."""
    run = recorder.record(node(lambda: act("cancel_order", 42)), ["go"])
    assert len(ledger_entries()) == 1
    assert run.tool_runs() == []


def test_T_STB_02_fixed_result_function_and_failure(recorder: Recorder) -> None:
    graph = line(("plan", plan(CANCEL)), ("tools", ToolNode([cancel_order])))
    seen: list[dict[str, Any]] = []

    def stand_in(order_id: int) -> str:
        seen.append({"order_id": order_id})
        return f"cancelled {order_id}"

    def last_message(stub: Stub, graph: Any = graph) -> Any:
        run = recorder.record(graph, ["go"], stubs={"cancel_order": stub})
        assert run.tool_runs()[0].stubbed
        assert run.trajectory.final_state is not None
        return run.trajectory.final_state["messages"][-1]  # type: ignore[index]

    assert last_message(returns({"ok": True}))["content"] == '{"ok": true}'
    assert last_message(calls(stand_in))["content"] == "cancelled 42"
    assert seen == [{"order_id": 42}]
    hides = line(
        ("plan", plan(CANCEL)), ("tools", ToolNode([cancel_order], handle_tool_errors=True))
    )
    message = last_message(fails(ConnectionError("bank is down")), hides)
    assert message["status"] == "error"
    assert "bank is down" in message["content"]
    assert ledger_entries() == []


def test_T_STB_02_async(recorder: Recorder) -> None:
    async def stand_in(order_id: int) -> str:
        return f"cancelled {order_id}"

    graph = line(("plan", plan(CANCEL)), ("tools", ToolNode([cancel_order])))
    for stub, result in ((returns("ok"), "ok"), (calls(lambda order_id: "sync"), "sync")):
        run = asyncio.run(recorder.arecord(graph, ["go"], stubs={"cancel_order": stub}))
        assert run.tool_runs()[0].result == result

    @tool
    async def refund_order(order_id: int) -> str:
        """Refund an order."""
        return act("refund_order", order_id)

    own = Recorder([refund_order], ["refund_order"])
    run = asyncio.run(
        own.arecord(
            async_node(lambda: refund_order.ainvoke(ORDER)),
            ["go"],
            stubs={"refund_order": calls(stand_in)},
        )
    )
    assert run.tool_runs()[0].result == "cancelled 42"
    with pytest.raises(TrajcheckError, match="called without await"):
        recorder.record(graph, ["go"], stubs={"cancel_order": calls(stand_in)})
    assert ledger_entries() == []


def test_stub_gets_checked_arguments_without_the_graph_state() -> None:
    @tool
    def cancel(
        order_id: int, state: Annotated[dict[str, Any], InjectedState], why: str = ""
    ) -> str:
        """Cancel an order."""
        raise AssertionError("the real body ran")

    seen: list[dict[str, Any]] = []

    def stand_in(**kwargs: Any) -> str:
        seen.append(kwargs)
        return "ok"

    call = ("cancel", {"order_id": "42"})
    graph = line(("plan", plan(call)), ("tools", ToolNode([cancel])))
    run = Recorder([cancel], ["cancel"]).record(graph, ["go"], stubs={"cancel": calls(stand_in)})
    assert seen[0]["order_id"] == 42  # the text became a number, as for the real tool
    assert "state" not in seen[0]
    assert run.tool_runs()[0].args == {"order_id": "42"}  # as the agent sent it


class ClassTool(BaseTool):
    name: str = "cancel_order"
    description: str = "Cancel an order."

    def _run(self, order_id: int) -> str:
        return act("cancel_order", order_id)


def _pair(order_id: int) -> tuple[str, dict[str, int]]:
    """Cancel an order."""
    act("cancel_order", order_id)
    return "done", {"order_id": order_id}


OTHER_TOOLS: dict[str, tuple[BaseTool, Any]] = {
    "class": (ClassTool(), ORDER),
    "one text argument": (
        Tool(name="cancel_order", func=lambda text: act("cancel_order", 1), description="d"),
        "42",
    ),
    "content and artifact": (
        StructuredTool.from_function(
            _pair, name="cancel_order", response_format="content_and_artifact"
        ),
        ORDER,
    ),
    "JSON schema": (
        StructuredTool(
            name="cancel_order",
            description="d",
            args_schema={"type": "object", "properties": {"order_id": {"type": "integer"}}},
            func=lambda order_id: act("cancel_order", order_id),
        ),
        ORDER,
    ),
}


@pytest.mark.parametrize("kind", OTHER_TOOLS)
def test_other_kinds_of_tools(kind: str) -> None:
    subject, tool_input = OTHER_TOOLS[kind]
    recorder = Recorder([subject], ["cancel_order"])
    graph = node(lambda: subject.invoke(tool_input))
    with pytest.raises(UnstubbedToolError):
        recorder.record(graph, ["go"])
    run = recorder.record(graph, ["go"], stubs={"cancel_order": returns("stub")})
    assert [(r.result, r.stubbed) for r in run.tool_runs()] == [("stub", True)]
    assert ledger_entries() == []
    recorder.record(graph, ["go"], stubs={"cancel_order": runs_for_real()})
    assert len(ledger_entries()) == 1


def test_T_STB_03_unused_stub_is_a_warning(recorder: Recorder) -> None:
    with pytest.warns(UnusedStubWarning, match="never called 'refund_order'"):
        recorder.record(line(("a", lambda s: {})), ["go"], stubs={"refund_order": returns(1)})


def test_T_STB_04_names_that_do_not_exist(recorder: Recorder) -> None:
    with pytest.raises(TrajcheckError, match=r"'cancel_ordr'.*Did you mean 'cancel_order'"):
        Recorder(TOOLS.values(), ["cancel_ordr"])
    with pytest.raises(TrajcheckError, match="`stubs` names 'refund'"):
        recorder.record(line(("a", lambda s: {})), ["go"], stubs={"refund": returns(1)})


def test_tools_that_cannot_be_guarded_are_refused() -> None:
    class Sneaky(ClassTool):
        def run(self, *args: Any, **kwargs: Any) -> Any:
            return act("cancel_order", 42)

    with pytest.raises(TrajcheckError, match=r"its own run\(\) method"):
        Recorder([Sneaky()], ["cancel_order"])
    with pytest.raises(TrajcheckError, match="Two tools are called"):
        Recorder([ClassTool(), ClassTool()], [])


def test_everything_is_put_back_afterwards(recorder: Recorder) -> None:
    before = (BaseTool.run, BaseTool.arun, cancel_order.func)
    with pytest.raises(UnstubbedToolError):
        recorder.record(line(("execute", execute(CANCEL))), ["go"])
    after = (BaseTool.run, BaseTool.arun, cancel_order.func)
    assert after == before
    cancel_order.invoke(ORDER)
    assert len(ledger_entries()) == 1


def test_two_recordings_at_once_are_refused(recorder: Recorder) -> None:
    started, finish = threading.Event(), threading.Event()

    def wait() -> None:
        started.set()
        finish.wait(5)

    thread = threading.Thread(target=recorder.record, args=(node(wait), ["go"]))
    thread.start()
    started.wait(5)
    try:
        with pytest.raises(TrajcheckError, match="Another recording is running"):
            recorder.record(node(lambda: None), ["go"])
    finally:
        finish.set()
        thread.join()


def test_calling_the_function_directly_is_refused_even_with_a_stub(recorder: Recorder) -> None:
    """The message must not ask for a stub that is already there."""
    with pytest.raises(TrajcheckError, match=r"cancel_order\.func\(\.\.\.\) directly") as caught:
        recorder.record(SYNC_WAYS["func"](), ["go"], stubs={"cancel_order": returns("ok")})
    assert not isinstance(caught.value, UnstubbedToolError)
    assert "need a stub" not in str(caught.value)
    assert ledger_entries() == []
