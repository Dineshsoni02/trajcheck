"""The recorder on real LangGraph graphs."""

import asyncio
import contextlib
import operator
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Any, TypedDict

import pytest
from hard_cases import (
    CANCEL,
    LOOKUP,
    REFUND,
    TOOLS,
    State,
    approval,
    asks,
    async_only,
    batch,
    each_turn,
    execute,
    finished_beside_a_pause,
    in_subgraph,
    line,
    loops,
    one_after_another,
    pause_inside_tool,
    plan,
    retried,
    two_at_once,
)
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt
from shop_agent import build_graph, ledger_entries

from trajcheck import (
    ModelMessage,
    NodeRun,
    Pause,
    Recorder,
    Resume,
    Run,
    ToolRun,
    TrajcheckError,
    Trajectory,
    UserMessage,
    approve,
    calls,
    edit,
    fails,
    happens_before,
    parse_trajectory,
    reject,
    returns,
    runs_for_real,
)

RISKY = ("cancel_order", "refund_order")
CANCEL_STUB = {"cancel_order": returns("ok")}
STUBS = {name: returns({"ok": True}) for name in RISKY}


@pytest.fixture
def recorder() -> Recorder:
    return Recorder(TOOLS.values(), RISKY)


def kinds(run: Run) -> list[str]:
    return [e.kind for e in run.events]


def nodes(run: Run) -> list[tuple[str, str]]:
    return [(e.node, e.outcome) for e in run.events if isinstance(e, NodeRun)]


def comparable(trajectory: Trajectory) -> dict[str, Any]:
    """Everything except times and message ids."""
    data = trajectory.model_dump(mode="json", exclude={"final_state"})
    for event in data["events"]:
        event.pop("at")
        event.pop("duration_ms", None)
    return data


def test_T_REC_01_linear_graph(recorder: Recorder) -> None:
    run = recorder.record(line(("a", lambda s: {}), ("b", lambda s: {})), ["hi"])
    assert nodes(run) == [("a", "ok"), ("b", "ok")]
    steps = [e.path[0].step for e in run.events if isinstance(e, NodeRun)]
    assert steps == [1, 2]
    assert happens_before(run.events[1], run.events[2])
    assert run.trajectory.status == "completed"
    assert parse_trajectory(run.trajectory.model_dump_json()) == run.trajectory


def test_T_REC_02_tool_call_result_and_error(recorder: Recorder) -> None:
    graph = line(("plan", plan(LOOKUP)), ("execute", execute(LOOKUP)))
    run = recorder.record(graph, ["status?"], stubs={"lookup_order": returns("shipped")})
    message = next(e for e in run.events if isinstance(e, ModelMessage))
    (found,) = run.tool_runs()
    assert (message.tool_calls[0].name, message.tool_calls[0].args) == LOOKUP
    assert (found.name, found.args, found.call_id) == (*LOOKUP, "c0")
    assert (found.result, found.outcome, found.stubbed) == ("shipped", "ok", True)

    broken = calls(lambda order_id: 1 / 0)
    failed = recorder.record(graph, ["x"], stubs={"lookup_order": broken}, expect="error")
    (found,) = failed.tool_runs()
    assert found.outcome == "error"
    assert found.error is not None
    assert found.error.type == "ZeroDivisionError"
    assert failed.trajectory.status == "error"


def test_an_agent_that_crashes_shows_its_own_error(recorder: Recorder) -> None:
    def crash(state: State) -> Any:
        raise KeyError("the agent's own bug")

    with pytest.raises(KeyError, match="own bug"):
        recorder.record(line(("crash", crash)), ["hi"])


def test_T_REC_03_calls_from_one_message_have_no_order(recorder: Recorder) -> None:
    run = recorder.record(batch(), ["go"], answers=[approve()], stubs=STUBS)
    cancel, refund = run.tool_runs()
    assert not happens_before(cancel, refund)
    assert not happens_before(refund, cancel)
    reply = next(e for e in run.events if isinstance(e, Resume))
    assert happens_before(reply, cancel)


def test_T_REC_04_parallel_nodes(recorder: Recorder) -> None:
    graph = StateGraph(State)
    for name in ("left", "right"):
        graph.add_node(name, lambda s: {})
        graph.add_edge(START, name)
    graph.add_node("join", lambda s: {})
    graph.add_edge(["left", "right"], "join")
    run = recorder.record(graph.compile(), ["go"])
    found = {e.node: e for e in run.events if isinstance(e, NodeRun)}
    assert set(found) == {"left", "right", "join"}
    assert not happens_before(found["left"], found["right"])
    assert not happens_before(found["right"], found["left"])
    assert happens_before(found["left"], found["join"])


def test_T_REC_04_same_node_sent_several_inputs(recorder: Recorder) -> None:
    class Fan(TypedDict):
        done: Annotated[list[int], operator.add]

    graph = StateGraph(Fan)
    graph.add_node("work", lambda n: {"done": [n]})
    graph.add_conditional_edges(START, lambda s: [Send("work", 1), Send("work", 2)], ["work"])
    run = recorder.record(graph.compile(), [{"done": []}])
    first, second = (e for e in run.events if isinstance(e, NodeRun))
    assert first.path[0].task != second.path[0].task
    assert not happens_before(first, second)


def test_T_REC_05_pause_in_a_subgraph_is_recorded_once_with_its_path(recorder: Recorder) -> None:
    run = recorder.record(in_subgraph(), ["go"], answers=[approve()], stubs=CANCEL_STUB)
    (pause,) = run.pauses
    assert [f.node for f in pause.path] == ["orders", "approval"]
    (cancel,) = run.tool_runs()
    assert [f.node for f in cancel.path] == ["orders", "execute", "cancel_order"]


def test_graphs_called_twice_in_one_node_have_no_false_order(recorder: Recorder) -> None:
    """Their step numbers both start at 1, so the numbers must not be compared."""
    long = line(("a", lambda s: {}), ("b", lambda s: {}), checkpointer=None)
    short = line(("c", lambda s: {}), checkpointer=None)

    def both(state: State) -> dict[str, Any]:
        long.invoke({"messages": []})
        short.invoke({"messages": []})
        return {}

    run = recorder.record(line(("both", both)), ["go"])
    found = {e.node: e for e in run.events if isinstance(e, NodeRun)}
    assert happens_before(found["a"], found["b"])
    assert not happens_before(found["c"], found["b"])
    assert not happens_before(found["b"], found["c"])


def test_T_REC_06_async_gives_the_same_trajectory(recorder: Recorder) -> None:
    options: dict[str, Any] = {"answers": [approve()], "stubs": STUBS}
    sync = recorder.record(build_graph(), ["go"], **options)
    other = asyncio.run(recorder.arecord(build_graph(), ["go"], **options))
    assert comparable(sync.trajectory) == comparable(other.trajectory)


def test_T_REC_06_async_only_graph(recorder: Recorder) -> None:
    run = asyncio.run(
        recorder.arecord(async_only(), ["go"], answers=[approve()], stubs={RISKY[0]: returns("x")})
    )
    assert [(r.name, r.result) for r in run.tool_runs()] == [("cancel_order", "x")]
    assert ledger_entries() == []


def test_T_REC_07_pause_answer_and_what_follows(recorder: Recorder) -> None:
    run = recorder.record(build_graph(), ["go"], answers=[approve()], stubs=STUBS)
    (pause,) = run.pauses
    reply = next(e for e in run.events if isinstance(e, Resume))
    assert pause.payload == asks(CANCEL, REFUND)
    assert pause.requests is not None
    assert [(r.name, r.args) for r in pause.requests] == [CANCEL, REFUND]
    assert reply.value == {"decisions": [{"type": "approve"}, {"type": "approve"}]}
    assert reply.decisions is not None
    assert [d.type for d in reply.decisions] == ["approve", "approve"]
    assert happens_before(pause, reply)
    after = run.events[reply.seq + 1 :]
    assert [e.node for e in after if isinstance(e, NodeRun)] == ["approval", "execute", "agent"]


def test_T_REC_08_failed_attempt_and_retry_are_both_recorded(recorder: Recorder) -> None:
    run = recorder.record(
        retried(acts_before_failing=False),
        ["go"],
        answers=[approve()],
        stubs={"cancel_order": runs_for_real()},
    )
    assert [(r.attempt, r.outcome) for r in run.tool_runs()] == [(1, "error"), (2, "ok")]
    execute_runs = [e for e in run.events if isinstance(e, NodeRun) and e.node == "execute"]
    assert [(n.attempt, n.outcome) for n in execute_runs] == [(1, "error"), (2, "ok")]


def test_T_REC_08_run_again_after_success_is_not_a_retry(recorder: Recorder) -> None:
    run = recorder.record(
        retried(acts_before_failing=True),
        ["go"],
        answers=[approve()],
        stubs={"cancel_order": returns("ok")},
    )
    assert [(r.attempt, r.outcome) for r in run.tool_runs()] == [(1, "ok"), (1, "ok")]


def test_T_REC_08_same_call_again_without_an_id_is_not_called_a_retry(recorder: Recorder) -> None:
    """Inside one attempt of a node it may be a second call, so the gate must ask for approval."""

    def twice(state: State) -> dict[str, Any]:
        for _ in range(2):
            with contextlib.suppress(ConnectionError):
                TOOLS["cancel_order"].invoke(CANCEL[1])
        return {}

    graph = line(("ask", approval(CANCEL)), ("twice", twice))
    down = {"cancel_order": fails(ConnectionError("down"))}
    run = recorder.record(graph, ["go"], answers=[approve()], stubs=down)
    assert [(r.attempt, r.outcome) for r in run.tool_runs()] == [(1, "error"), (1, "error")]
    assert [f.verdict for f in run.gate().findings] == ["passed", "failed"]


def test_T_REC_08_attempt_number_survives_a_pause() -> None:
    tries = iter(range(9))

    @tool
    def cancel_order(order_id: int) -> str:
        """Fails once, then asks, then cancels."""
        if next(tries) == 0:
            raise ConnectionError("down")
        interrupt(asks(CANCEL))
        return "ok"

    def run_it(state: State) -> dict[str, Any]:
        call = {"type": "tool_call", "name": CANCEL[0], "args": CANCEL[1], "id": "c"}
        cancel_order.invoke(call)
        return {}

    run = Recorder([cancel_order], ["cancel_order"]).record(
        line(("run", run_it), retry="run"),
        ["go"],
        answers=[approve()],
        stubs={"cancel_order": runs_for_real()},
    )
    assert [(r.attempt, r.outcome) for r in run.tool_runs()] == [
        (1, "error"),
        (2, "paused"),
        (2, "ok"),
    ]


def test_a_bug_in_the_recorder_is_never_silent(
    recorder: Recorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    from trajcheck import _langgraph

    def broken(*args: Any) -> Any:
        raise ZeroDivisionError

    def careless(state: State) -> dict[str, Any]:
        with contextlib.suppress(Exception):
            TOOLS["lookup_order"].invoke(CANCEL[1])
        return {}

    monkeypatch.setattr(_langgraph, "plain_args", broken)
    with pytest.raises(TrajcheckError, match="failed to record this run"):
        recorder.record(line(("careless", careless)), ["go"])


def test_T_REC_09_three_turns(recorder: Recorder) -> None:
    run = recorder.record(
        each_turn(),
        ["one", "two", "three"],
        answers=[approve(), reject(), approve()],
        stubs={"cancel_order": returns("ok")},
    )
    said = [(e.turn, e.text) for e in run.events if isinstance(e, UserMessage)]
    assert said == [(0, "one"), (1, "two"), (2, "three")]
    assert [r.turn for r in run.tool_runs()] == [0, 2]
    assert [r.args["order_id"] for r in run.tool_runs()] == [1, 3]


def test_T_REC_12_work_finished_before_a_pause_is_not_recorded_again(recorder: Recorder) -> None:
    run = recorder.record(
        finished_beside_a_pause(), ["go"], answers=[approve()], stubs={"cancel_order": returns("x")}
    )
    assert [n for n in nodes(run) if n[0] == "lookup"] == [("lookup", "ok")]
    assert len(run.tool_runs("lookup_order")) == 1


def test_T_REC_13_two_open_pauses_each_get_their_own_answer(recorder: Recorder) -> None:
    for answers in (
        [approve("cancel_order"), reject("refund_order")],
        [reject("refund_order"), approve("cancel_order")],
    ):
        run = recorder.record(
            two_at_once(), ["go"], answers=answers, stubs={"cancel_order": returns("ok")}
        )
        assert len(run.pauses) == 2
        assert [r.name for r in run.tool_runs()] == ["cancel_order"]
        asked = {p.pause_id: p.requests[0].name for p in run.pauses if p.requests}
        said = {
            asked[e.pause_id]: e.decisions[0].type
            for e in run.events
            if isinstance(e, Resume) and e.decisions
        }
        assert said == {"cancel_order": "approve", "refund_order": "reject"}


def test_T_REC_13_pauses_one_after_another(recorder: Recorder) -> None:
    run = recorder.record(
        one_after_another(),
        ["go"],
        answers=[approve(), reject()],
        stubs={"cancel_order": returns("ok")},
    )
    interesting = [e.kind for e in run.events if not isinstance(e, NodeRun | UserMessage)]
    assert interesting == ["pause", "resume", "tool_run", "pause", "resume"]


def test_T_REC_13_only_one_of_two_open_pauses_is_answered(recorder: Recorder) -> None:
    """LangGraph raises the unanswered one again. It is still one pause."""
    run = recorder.record(two_at_once(), ["go"], answers=[approve("refund_order")], expect="paused")
    assert len(run.pauses) == 2
    assert kinds(run).count("resume") == 1
    assert run.trajectory.status == "paused"
    assert run.tool_runs() == []


def test_a_node_that_asks_again_after_a_bad_answer(recorder: Recorder) -> None:
    def ask(state: State) -> dict[str, Any]:
        while interrupt("How many?") != 3:
            pass
        return {}

    run = recorder.record(line(("ask", ask)), ["go"], answers=[approve(sends=2), approve(sends=3)])
    assert [e.kind for e in run.events if isinstance(e, Pause | Resume)] == [
        "pause",
        "resume",
        "pause",
        "resume",
    ]


def test_T_REC_14_pause_inside_a_tool(recorder: Recorder) -> None:
    run = recorder.record(
        pause_inside_tool(), ["go"], answers=[approve()], stubs={RISKY[0]: runs_for_real()}
    )
    assert [(r.outcome, r.attempt) for r in run.tool_runs()] == [("paused", 1), ("ok", 1)]
    (pause,) = run.pauses
    assert pause.path[-1].node == "cancel_order"


def test_T_REC_15_unexpected_pause_and_unused_answer(recorder: Recorder) -> None:
    with pytest.raises(TrajcheckError, match=r"no answer for it.*cancel_order"):
        recorder.record(build_graph(), ["go"], stubs=STUBS)
    with pytest.raises(TrajcheckError, match=r"1 answer\(s\) were never used"):
        recorder.record(build_graph(), ["go"], answers=[approve(), reject()], stubs=STUBS)
    with pytest.raises(TrajcheckError, match="no answer for it"):
        recorder.record(build_graph(), ["go"], answers=[approve("lookup_order")], stubs=STUBS)


def test_T_REC_16_agent_that_loops(recorder: Recorder) -> None:
    with pytest.raises(TrajcheckError, match="did not finish within 7 steps"):
        recorder.record(loops(), ["go"], max_steps=7)


def test_T_REC_17_unanswered_pause_is_never_completed(recorder: Recorder) -> None:
    run = recorder.record(build_graph(), ["go"], expect="paused")
    assert run.trajectory.status == "paused"
    assert [r.name for r in run.tool_runs()] == ["lookup_order"]
    with pytest.raises(TrajcheckError, match="ended as 'completed'"):
        recorder.record(line(("a", lambda s: {})), ["go"], expect="paused")


def test_T_REC_17_static_breakpoint_is_a_pause(recorder: Recorder) -> None:
    graph = line(("execute", execute(CANCEL)), interrupt_before=["execute"])
    run = recorder.record(graph, ["go"], expect="paused")
    assert run.pauses[0].payload == {"breakpoint": ["execute"]}
    assert run.pauses[0].requests is None


def test_edited_and_mixed_answers(recorder: Recorder) -> None:
    run = recorder.record(
        batch(),
        ["go"],
        answers=[[edit({"order_id": 43}), reject(message="keep it")]],
        stubs={"cancel_order": returns("ok")},
    )
    assert [(r.name, r.args) for r in run.tool_runs()] == [("cancel_order", {"order_id": 43})]
    reply = next(e for e in run.events if isinstance(e, Resume))
    assert reply.value == {
        "decisions": [
            {
                "type": "edit",
                "edited_action": {"name": "cancel_order", "args": {"order_id": 43}},
            },
            {"type": "reject", "message": "keep it"},
        ]
    }


@pytest.mark.parametrize(
    ("answers", "problem"),
    [
        ([[approve()]], "1 answers for a pause about 2 calls"),
        ([edit({"order_id": 1})], "Give a list with one answer each"),
        ([[approve("refund_order"), approve()]], "met a question about cancel_order"),
    ],
)
def test_answers_that_do_not_fit(recorder: Recorder, answers: Any, problem: str) -> None:
    with pytest.raises(TrajcheckError, match=problem):
        recorder.record(batch(), ["go"], answers=answers, stubs=STUBS)


def test_unknown_pause_format_needs_sends(recorder: Recorder) -> None:
    graph = line(("ask", lambda s: {"answers": {"a": interrupt("Sure?")}}))
    with pytest.raises(TrajcheckError, match=r"approve\(sends=True\)"):
        recorder.record(graph, ["go"], answers=[approve()])
    run = recorder.record(graph, ["go"], answers=[approve(sends="yes")])
    assert run.trajectory.final_state is not None
    assert run.trajectory.final_state["answers"] == {"a": "yes"}


def test_swallowed_interrupt_is_not_a_pause(recorder: Recorder) -> None:
    def ask(state: State) -> dict[str, Any]:
        with contextlib.suppress(Exception):  # the bug under test
            approval(CANCEL)(state)
        return {}

    assert recorder.record(line(("ask", ask)), ["go"]).pauses == []


@pytest.mark.parametrize("own", [None, [], "manager"])
def test_the_users_callbacks_and_config_are_kept(recorder: Recorder, own: Any) -> None:
    from langchain_core.callbacks import BaseCallbackHandler, CallbackManager

    seen: list[str] = []

    class Mine(BaseCallbackHandler):
        def on_tool_start(self, serialized: Any, input_str: str, **kwargs: Any) -> None:
            seen.append(serialized["name"])

    callbacks: Any = CallbackManager([], [Mine()]) if own == "manager" else [Mine()]
    config = {"callbacks": callbacks, "configurable": {"thread_id": "mine"}}
    graph = line(("execute", execute(LOOKUP)))
    run = recorder.record(graph, ["go"], config=config)
    assert seen == ["lookup_order"]
    assert len(run.tool_runs()) == 1
    assert graph.get_state({"configurable": {"thread_id": "mine"}}).values["messages"]
    assert len(callbacks if own != "manager" else callbacks.inheritable_handlers) == 1


def test_model_usage_and_runtime_context(recorder: Recorder) -> None:
    from langchain_core.messages import AIMessage
    from langgraph.runtime import Runtime
    from shop_agent import ScriptedModel

    class Context(TypedDict):
        tenant: str

    def ask_model(state: State, runtime: Runtime[Context]) -> dict[str, Any]:
        answer = AIMessage(
            runtime.context["tenant"],
            usage_metadata={"input_tokens": 3, "output_tokens": 2, "total_tokens": 5},
            response_metadata={"model_name": "fake-1"},
        )
        return {"messages": [ScriptedModel(messages=iter([answer])).invoke("x")]}

    graph: Any = StateGraph(State, context_schema=Context)
    graph.add_node("m", ask_model)
    graph.add_edge(START, "m")
    graph.add_edge("m", END)
    run = recorder.record(graph.compile(), ["go"], context={"tenant": "a"})
    found = next(e for e in run.events if isinstance(e, ModelMessage))
    assert (found.text, found.model) == ("a", "fake-1")
    assert found.usage is not None
    assert found.usage.input_tokens == 3


def test_values_json_cannot_hold_are_still_recorded() -> None:
    @tool
    def odd(value: Any) -> Any:
        """Takes and returns awkward values."""
        return ToolRun

    def run_it(state: State) -> dict[str, Any]:
        cycle: list[Any] = []
        cycle.append(cycle)
        for value in (float("nan"), {1}, object(), cycle, "\ud800", {1: 2}):
            odd.invoke({"value": value})
        return {}

    run = Recorder([odd], []).record(line(("n", run_it)), ["go"])
    assert len(run.tool_runs()) == 6
    assert parse_trajectory(run.trajectory.model_dump_json()) == run.trajectory


def test_a_graph_without_a_checkpointer(recorder: Recorder) -> None:
    graph = line(("execute", execute(LOOKUP)), checkpointer=None)
    run = recorder.record(graph, ["go"])
    assert len(run.tool_runs()) == 1
    assert run.trajectory.final_state is not None


@pytest.mark.parametrize("turns", ["Cancel order 42", []])
def test_turns_must_be_a_list(recorder: Recorder, turns: Any) -> None:
    with pytest.raises(TrajcheckError, match="`turns` must be a list"):
        recorder.record(build_graph(), turns)


# --- facts about LangGraph that the adapter relies on ---


def test_langgraph_calls_no_callbacks_for_a_tool_started_with_run() -> None:
    """Why tools are recorded at BaseTool.run, and not only through the graph's callbacks."""
    from langchain_core.callbacks import BaseCallbackHandler

    seen: list[str] = []

    class Handler(BaseCallbackHandler):
        def on_tool_start(self, serialized: Any, input_str: str, **kwargs: Any) -> None:
            seen.append(serialized["name"])

    def run_it(state: State) -> dict[str, Any]:
        TOOLS["lookup_order"].run({"order_id": 42})
        return {}

    line(("n", run_it), checkpointer=None).invoke({"messages": []}, {"callbacks": [Handler()]})
    assert seen == []


def _tasks(graph: Any, value: Any, config: Any) -> list[dict[str, Any]]:
    return list(graph.stream(value, config, stream_mode="tasks"))


def test_langgraph_task_stream_hides_a_retried_attempt() -> None:
    graph = retried(acts_before_failing=False)
    config = {"configurable": {"thread_id": "t"}}
    _tasks(graph, {"messages": []}, config)
    from langgraph.types import Command

    resume: Command[Any] = Command(resume={"decisions": [{"type": "approve"}]})
    tasks = _tasks(graph, resume, config)
    finished = [t for t in tasks if t["name"] == "execute" and "result" in t]
    assert [t["error"] for t in finished] == [None]


def test_langgraph_task_stream_shows_finished_work_again_after_a_resume() -> None:
    from langgraph.types import Command

    graph = finished_beside_a_pause()
    config = {"configurable": {"thread_id": "t"}}
    _tasks(graph, {"messages": []}, config)
    resume: Command[Any] = Command(resume={"decisions": [{"type": "approve"}]})
    assert "lookup" in [t["name"] for t in _tasks(graph, resume, config)]


def test_langgraph_keeps_step_and_task_after_a_resume(recorder: Recorder) -> None:
    """Why the schema needs `segment` to tell before from after."""
    run = recorder.record(build_graph(), ["go"], answers=[approve()], stubs=STUBS)
    before, after = (e for e in run.events if isinstance(e, NodeRun) and e.node == "approval")
    assert before.path == after.path
    assert before.segment < after.segment


def test_langgraph_reports_a_subgraph_pause_at_every_level() -> None:
    """Why the recorder keeps only the innermost report."""
    from langchain_core.callbacks import BaseCallbackHandler

    raised: list[str] = []

    class Handler(BaseCallbackHandler):
        def on_chain_error(self, error: BaseException, **kwargs: Any) -> None:
            raised.extend(i.id for i in error.args[0])

    config: Any = {"configurable": {"thread_id": "t"}, "callbacks": [Handler()]}
    in_subgraph().invoke({"messages": []}, config)
    assert len(raised) > 1
    assert len(set(raised)) == 1


def test_recording_needs_no_free_pool_thread() -> None:
    """An agent whose sync nodes wait for async work holds all pool threads. It must not hang."""

    async def main(record: bool) -> None:
        loop = asyncio.get_running_loop()
        loop.set_default_executor(ThreadPoolExecutor(max_workers=1))

        def waits(state: State) -> dict[str, Any]:
            call = lookup.ainvoke({"order_id": 42})
            asyncio.run_coroutine_threadsafe(call, loop).result(timeout=5)
            return {}

        @tool("lookup_order")
        async def lookup(order_id: int) -> str:
            """Look an order up."""
            return "paid"

        graph = line(("waits", waits))
        if record:
            run = await Recorder([lookup], []).arecord(graph, ["go"])
            assert len(run.tool_runs("lookup_order")) == 1
        else:
            await graph.ainvoke({"messages": []}, {"configurable": {"thread_id": "1"}})

    asyncio.run(main(record=False))  # the agent alone is fine
    asyncio.run(main(record=True))
