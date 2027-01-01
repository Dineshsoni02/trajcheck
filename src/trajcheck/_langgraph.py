"""The adapter. The only module that touches LangGraph and LangChain internals.

Two sources are combined:

- Callbacks say what really started, where, and how it ended, including failed attempts that are
  retried. LangGraph does not call them for work it only replays after a resume.
- The output of each call to the graph says which pauses are open.

Tools are guarded by replacing `BaseTool.run` and `BaseTool.arun` while recording. Every way to
call a LangChain tool (`invoke`, `ainvoke`, `run`, `arun`, LangGraph's ToolNode) goes through one
of the two, also when the call does not carry LangGraph's callbacks.
"""

from __future__ import annotations

import functools
import inspect
import json
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib.metadata import version
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler, BaseCallbackManager
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_core.runnables.config import ensure_config
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.constants import START
from langgraph.errors import GraphBubbleUp, GraphInterrupt, GraphRecursionError
from langgraph.types import Command
from pydantic_core import to_json

from trajcheck.errors import TrajcheckError, UnstubbedToolError
from trajcheck.schema import (
    ErrorInfo,
    Event,
    Frame,
    ModelMessage,
    NodeRun,
    Pause,
    Resume,
    ToolCall,
    ToolRun,
    Usage,
    UserMessage,
)
from trajcheck.stubs import Stub

LANGGRAPH_VERSION = version("langgraph")
StepLimitReached = GraphRecursionError

_REAL_RUN = BaseTool.run
_REAL_ARUN = BaseTool.arun
_one_at_a_time = threading.Lock()


def to_plain(value: Any) -> Any:
    """Turn any Python value into what JSON can hold. Unknown objects become their repr."""
    try:
        return json.loads(to_json(value, fallback=repr, inf_nan_mode="strings"))
    except Exception:  # cyclic data, text that is not valid Unicode, a broken __repr__
        return f"<{type(value).__name__} at {id(value):#x} that cannot be written as JSON>"


def plain_args(args: Mapping[Any, Any]) -> dict[str, Any]:
    return {str(name): to_plain(value) for name, value in args.items()}


def error_info(error: BaseException) -> ErrorInfo:
    return ErrorInfo(type=type(error).__name__, message=to_plain(str(error)))


class Collector(BaseCallbackHandler):
    """Collects events. Parallel nodes call it from several threads."""

    raise_error = True
    run_inline = True  # else async graphs need a free pool thread per event, and can hang

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.segment = 0
        self.turn = 0
        self.broken: BaseException | None = None
        self._lock = threading.RLock()
        self._runs: dict[uuid.UUID, dict[str, Any]] = {}
        """Started nodes and tools, by LangChain run id."""
        self._parents: dict[uuid.UUID, uuid.UUID | None] = {}
        self._frames: dict[uuid.UUID, Frame] = {}
        self._names: dict[uuid.UUID, str] = {}
        self._tasks: dict[str, str] = {}
        self._counts: Counter[str] = Counter()
        self._announced: dict[uuid.UUID, tuple[str | None, bool]] = {}
        self._raised: dict[tuple[int, str], dict[str, Any]] = {}
        """Where each pause was raised: the innermost node or tool, by segment and pause id."""

    # Called by the recorder

    def add(self, kind: str, **fields: Any) -> dict[str, Any]:
        """Append an event that happened outside the graph, or at a place still to be resolved."""
        event = {
            "kind": kind,
            "segment": self.segment,
            "turn": self.turn,
            "at": datetime.now(UTC),
            "run": None,
        } | fields
        with self._lock:
            self.events.append(event)
        return event

    def announce_tool(self, run_id: uuid.UUID, call_id: str | None, stubbed: bool) -> None:
        self._announced[run_id] = (call_id, stubbed)

    def confirm_pauses(self, open_pauses: Sequence[tuple[str, Any]], known: set[str]) -> None:
        """Turn the raised interrupts that really paused the graph into events.

        `known` are the pauses that were open before; LangGraph raises those again if only some
        pauses were answered.
        """
        for raw_id, payload in open_pauses:
            raised = self._raised.get((self.segment, raw_id))
            if raw_id in known:
                continue
            if raised is None:
                self.add("pause", raw_id=raw_id, payload=payload)
            else:
                raised.update(kind="pause", payload=payload)
        with self._lock:
            self.events = [e for e in self.events if e["kind"] != "raised"]

    def finish(self) -> tuple[Event, ...]:
        self._separate_nested_graphs()
        return tuple(self._build(seq, event) for seq, event in enumerate(self.events))

    # Callbacks

    def _guarded(self, function: Callable[[], None]) -> None:
        """An error in here must stop the recording, even if the agent swallows it."""
        try:
            with self._lock:
                function()
        except Exception as error:
            self.broken = self.broken or error
            raise

    def on_chain_start(
        self,
        serialized: Any,
        inputs: Any,
        *,
        run_id: uuid.UUID,
        parent_run_id: uuid.UUID | None = None,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        def started() -> None:
            self._parents[run_id] = parent_run_id
            self._names[run_id] = str(kwargs.get("name"))
            where = metadata or {}
            is_node = any(tag.startswith("graph:step:") for tag in tags or ())
            if not is_node or where.get("langgraph_node") == START:
                return
            node, place = str(where["langgraph_node"]), str(where["langgraph_checkpoint_ns"])
            task = self._task(node, place)
            self._frames[run_id] = Frame(step=where["langgraph_step"], node=node, task=task)
            self._start_run(run_id, "node_run", (task,), node=node)

        self._guarded(started)

    def on_chain_end(self, outputs: Any, *, run_id: uuid.UUID, **kwargs: Any) -> None:
        self._guarded(lambda: self._end_run(run_id))

    def on_chain_error(self, error: BaseException, *, run_id: uuid.UUID, **kwargs: Any) -> None:
        self._guarded(lambda: self._end_run(run_id, error))

    def on_tool_start(
        self,
        serialized: dict[str, Any],
        input_str: str,
        *,
        run_id: uuid.UUID,
        parent_run_id: uuid.UUID | None = None,
        inputs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        def started() -> None:
            self._parents[run_id] = parent_run_id
            name = serialized["name"]
            call_id, stubbed = self._announced.get(run_id, (None, False))
            args = plain_args(inputs if inputs is not None else {"input": input_str})
            task = call_id or self._task(name, str(run_id))
            self._frames[run_id] = Frame(step=0, node=name, task=task)
            node_run = self._enclosing(parent_run_id, "node_run")
            place = node_run["same"] if node_run else None
            self._start_run(
                run_id,
                "tool_run",
                (place, call_id, name, json.dumps(args, sort_keys=True)),
                node_attempt=node_run["attempt"] if node_run else 1,
                name=name,
                args=args,
                call_id=call_id,
                stubbed=stubbed,
            )

        self._guarded(started)

    def on_tool_end(self, output: Any, *, run_id: uuid.UUID, **kwargs: Any) -> None:
        def ended() -> None:
            failed = None
            result = output
            if isinstance(output, ToolMessage):
                result = output.content
                if output.status == "error":
                    failed = ErrorInfo(type="ToolMessage", message=to_plain(str(result)))
            self._end_run(run_id, failed, result=to_plain(result))

        self._guarded(ended)

    def on_tool_error(self, error: BaseException, *, run_id: uuid.UUID, **kwargs: Any) -> None:
        self._guarded(lambda: self._end_run(run_id, error))

    def on_llm_start(
        self,
        serialized: Any,
        prompts: Any,
        *,
        run_id: uuid.UUID,
        parent_run_id: uuid.UUID | None = None,
        **kwargs: Any,
    ) -> None:
        self._parents[run_id] = parent_run_id

    def on_chat_model_start(self, serialized: Any, messages: Any, **kwargs: Any) -> None:
        self.on_llm_start(serialized, messages, **kwargs)

    def on_llm_end(self, response: LLMResult, *, run_id: uuid.UUID, **kwargs: Any) -> None:
        def ended() -> None:
            first = response.generations[0][0]
            message = first.message if isinstance(first, ChatGeneration) else None
            fields: dict[str, Any] = {"text": to_plain(first.text), "tool_calls": ()}
            if isinstance(message, AIMessage):
                fields["tool_calls"] = tuple(
                    ToolCall(id=c["id"], name=c["name"], args=plain_args(c["args"]))
                    for c in message.tool_calls
                )
                fields["model"] = message.response_metadata.get("model_name")
                if used := message.usage_metadata:
                    fields["usage"] = Usage(
                        input_tokens=used["input_tokens"], output_tokens=used["output_tokens"]
                    )
            self.add("model_message", run=run_id, **fields)

        self._guarded(ended)

    # Details

    def _task(self, name: str, unique: str) -> str:
        """A short, readable name for a LangGraph task, instead of its long id."""
        if unique not in self._tasks:
            self._counts[name] += 1
            self._tasks[unique] = f"{name}:{self._counts[name]}"
        return self._tasks[unique]

    def _enclosing(self, run_id: uuid.UUID | None, kind: str) -> dict[str, Any] | None:
        while run_id is not None:
            run = self._runs.get(run_id)
            if run is not None and run["kind"] == kind:
                return run
            run_id = self._parents.get(run_id)
        return None

    def _start_run(
        self, run_id: uuid.UUID, kind: str, same: Any, node_attempt: int = 1, **fields: Any
    ) -> None:
        """`same` identifies the work, so that a retry can be told from new work."""
        before = next(
            (e for e in reversed(self.events) if e["kind"] == kind and e["same"] == same), None
        )
        attempt = 1
        if before is not None and before["outcome"] == "paused":
            attempt = before["attempt"]
        elif before is not None and before["outcome"] == "error":
            # Without a call id, the same call again in one attempt of a node may be a second call.
            named = kind == "node_run" or fields["call_id"] is not None
            if named or node_attempt > before["node_attempt"]:
                attempt = before["attempt"] + 1
        self._runs[run_id] = self.add(
            kind,
            run=run_id,
            same=same,
            attempt=attempt,
            node_attempt=node_attempt,
            outcome=None,
            started=time.perf_counter(),
            **fields,
        )

    def _end_run(
        self, run_id: uuid.UUID, error: BaseException | ErrorInfo | None = None, **fields: Any
    ) -> None:
        run = self._runs.get(run_id)
        if isinstance(error, GraphInterrupt) and error.args:
            for interrupt in error.args[0]:
                key = (self.segment, interrupt.id)
                if key not in self._raised:
                    self._raised[key] = self.add("raised", run=run_id, raw_id=interrupt.id)
        if run is None or run["outcome"] is not None:
            return
        run["duration_ms"] = (time.perf_counter() - run["started"]) * 1000
        run.update(fields)
        if error is None:
            run["outcome"] = "ok"
        elif isinstance(error, GraphInterrupt):
            run["outcome"] = "paused"
        elif isinstance(error, GraphBubbleUp):  # a jump to the parent graph, not a failure
            run["outcome"] = "ok"
        else:
            run["outcome"] = "error"
            run["error"] = error if isinstance(error, ErrorInfo) else error_info(error)

    def _separate_nested_graphs(self) -> None:
        """If one node or tool calls graphs several times, their step numbers start again.

        Comparing those would claim a false order, so each such graph run gets its own frame.
        """
        graphs: dict[tuple[int, uuid.UUID | None], list[uuid.UUID]] = {}
        for run_id, run in self._runs.items():
            graph = self._parents[run_id]
            if run["kind"] != "node_run" or graph is None:
                continue
            outside = self._parents.get(graph)
            while outside is not None and outside not in self._frames:
                outside = self._parents.get(outside)
            found = graphs.setdefault((run["segment"], outside), [])
            if graph not in found:
                found.append(graph)
        for (_, outside), runs in graphs.items():
            if outside is not None and len(runs) > 1:
                for graph in runs:
                    name = self._names[graph]
                    self._frames[graph] = Frame(
                        step=0, node=name, task=self._task(name, str(graph))
                    )

    def _path(self, run_id: uuid.UUID | None) -> tuple[Frame, ...]:
        frames: list[Frame] = []
        while run_id is not None:
            if run_id in self._frames:
                frames.append(self._frames[run_id])
            run_id = self._parents.get(run_id)
        return tuple(reversed(frames))

    def _build(self, seq: int, event: dict[str, Any]) -> Event:
        common = {
            "seq": seq,
            "segment": event["segment"],
            "turn": event["turn"],
            "at": event["at"],
            "path": self._path(event["run"]),
        }
        kind = event["kind"]
        if kind == "user_message":
            return UserMessage(**common, text=event["text"])
        if kind == "model_message":
            return ModelMessage(
                **common,
                text=event["text"],
                tool_calls=event["tool_calls"],
                model=event.get("model"),
                usage=event.get("usage"),
            )
        if kind in ("pause", "resume"):
            pause_id = self._task("pause", event["raw_id"])
            if kind == "pause":
                return Pause(
                    **common,
                    pause_id=pause_id,
                    payload=to_plain(event["payload"]),
                    requests=event.get("requests"),
                )
            return Resume(
                **common,
                pause_id=pause_id,
                value=to_plain(event["value"]),
                decisions=event["decisions"],
            )
        common |= {
            "attempt": event["attempt"],
            "outcome": event["outcome"] or "error",
            "error": event.get("error"),
            "duration_ms": event.get("duration_ms"),
        }
        if event["outcome"] is None:
            common["error"] = ErrorInfo(type="Unfinished", message="Still running at the end")
        if kind == "node_run":
            return NodeRun(**common, node=event["node"])
        return ToolRun(
            **common,
            name=event["name"],
            args=event["args"],
            call_id=event["call_id"],
            stubbed=event["stubbed"],
            result=event.get("result"),
        )


class ToolGuard:
    """Stops undeclared and unstubbed risky tools, and puts stubs in place of the others."""

    def __init__(
        self,
        tools: Mapping[str, BaseTool],
        risky: frozenset[str],
        stubs: Mapping[str, Stub],
        collector: Collector,
    ) -> None:
        self.tools, self.risky, self.stubs = tools, risky, stubs
        self.collector = collector
        self.refused: list[TrajcheckError] = []
        self.used: set[str] = set()

    def _refuse(self, error: TrajcheckError) -> TrajcheckError:
        """Keep the error: the agent may swallow it, and the test must fail all the same."""
        self.refused.append(error)
        return error

    def _unstubbed(self, name: str) -> TrajcheckError:
        return self._refuse(
            UnstubbedToolError(
                f"The agent called the risky tool {name!r} and the test has no stub for it. "
                f"The tool did not run. Add it, for example: stubs={{{name!r}: returns(...)}}"
            )
        )

    def _admit(self, tool: BaseTool) -> tuple[BaseTool, bool]:
        """The tool to run, and if it is a stub. Raises before any tool body runs."""
        name = tool.name
        if name not in self.tools:
            raise self._refuse(
                TrajcheckError(
                    f"The agent called {name!r}, which is not in the recorder's `tools`. It did "
                    "not run. Declare it, and add it to `risky` if it has a side effect."
                )
            )
        stub = self.stubs.get(name)
        if stub is None:
            if name in self.risky:
                raise self._unstubbed(name)
            return tool, False
        self.used.add(name)
        return (tool, False) if stub.body is None else (_stand_in(tool, stub.body), True)

    def _prepare(
        self, tool: BaseTool, tool_input: Any, options: dict[str, Any]
    ) -> tuple[BaseTool, Any]:
        tool, stubbed = self._admit(tool)
        run_id = options.get("run_id") or uuid.uuid4()
        self.collector.announce_tool(run_id, options.get("tool_call_id"), stubbed)
        options["run_id"] = run_id
        options["callbacks"] = self._with_collector(options.get("callbacks"))
        if isinstance(tool_input, str) and len(tool.args) == 1 and isinstance(tool, StructuredTool):
            tool_input = {next(iter(tool.args)): tool_input}
        return tool, tool_input

    def _with_collector(self, callbacks: Any) -> Any:
        """Make sure this call is seen, even if it was made without LangGraph's callbacks."""
        if callbacks is None:
            callbacks = ensure_config().get("callbacks")
        if isinstance(callbacks, BaseCallbackManager):
            if self.collector not in callbacks.handlers:
                callbacks = callbacks.copy()
                callbacks.add_handler(self.collector)
            return callbacks
        handlers = list(callbacks or [])
        return handlers if self.collector in handlers else [*handlers, self.collector]

    @contextmanager
    def active(self) -> Iterator[None]:
        if not _one_at_a_time.acquire(blocking=False):
            raise TrajcheckError("Another recording is running in this process. Run one at a time.")
        guard = self

        def run(tool: BaseTool, tool_input: Any, *args: Any, **options: Any) -> Any:
            tool, tool_input = guard._prepare(tool, tool_input, options)
            return _REAL_RUN(tool, tool_input, *args, **options)

        async def arun(tool: BaseTool, tool_input: Any, *args: Any, **options: Any) -> Any:
            tool, tool_input = guard._prepare(tool, tool_input, options)
            return await _REAL_ARUN(tool, tool_input, *args, **options)

        closed: list[tuple[BaseTool, str, Any]] = []
        try:
            BaseTool.run = run  # type: ignore[method-assign, assignment]
            BaseTool.arun = arun  # type: ignore[method-assign, assignment]
            for name in self.risky:
                stub = self.stubs.get(name)
                if stub is None or stub.body is not None:
                    closed += self._close_side_doors(self.tools[name])
            yield
        finally:
            BaseTool.run = _REAL_RUN  # type: ignore[method-assign]
            BaseTool.arun = _REAL_ARUN  # type: ignore[method-assign]
            for tool, field, function in closed:
                setattr(tool, field, function)
            _one_at_a_time.release()

    def _close_side_doors(self, tool: BaseTool) -> Iterator[tuple[BaseTool, str, Any]]:
        """`tool.func(...)` skips the tool's run method. Refuse that for risky tools."""
        for field in ("func", "coroutine"):
            function = getattr(tool, field, None)
            if function is None:
                continue

            @functools.wraps(function)
            def refuse(*args: Any, _field: str = field, **kwargs: Any) -> Any:
                message = (
                    f"The agent called {tool.name}.{_field}(...) directly. That goes past the "
                    "tool, so trajcheck can neither record it nor use a stub, and refused it. The "
                    f"function did not run. In the agent, call {tool.name}.invoke(...) instead."
                )
                if tool.name in self.stubs:
                    raise self._refuse(TrajcheckError(message))
                raise self._refuse(
                    UnstubbedToolError(f"{message} The test will then need a stub for it.")
                )

            setattr(tool, field, refuse)
            yield tool, field, function


def _stand_in(tool: BaseTool, body: Callable[..., Any]) -> BaseTool:
    """The same tool with another body, so that arguments are still checked and converted."""
    schema = tool.tool_call_schema
    fields = (
        schema.get("properties", {})
        if isinstance(schema, dict)
        else getattr(schema, "model_fields", None) or getattr(schema, "__fields__", {})
    )

    def shape(result: Any) -> Any:
        pair = isinstance(result, tuple) and len(result) == 2
        return (result, None) if tool.response_format != "content" and not pair else result

    def call(args: Any, kwargs: dict[str, Any]) -> Any:
        return body(*args, **{k: v for k, v in kwargs.items() if k in fields})

    def sync_body(*args: Any, **kwargs: Any) -> Any:
        result = call(args, kwargs)
        if inspect.iscoroutine(result):
            result.close()
            raise TrajcheckError(f"{tool.name!r} was called without await, so its stub is sync.")
        return shape(result)

    async def async_body(*args: Any, **kwargs: Any) -> Any:
        result = call(args, kwargs)
        return shape(await result if inspect.isawaitable(result) else result)

    own = getattr(tool, "func", None) or getattr(tool, "coroutine", None)
    if own is not None:
        sync_body = functools.wraps(own)(sync_body)
        async_body = functools.wraps(own)(async_body)
        return tool.model_copy(update={"func": sync_body, "coroutine": async_body})
    return StructuredTool(
        name=tool.name,
        description=tool.description,
        args_schema=tool.args_schema or tool.get_input_schema(),
        func=sync_body,
        coroutine=async_body,
        response_format=tool.response_format,
        handle_tool_error=tool.handle_tool_error,
        handle_validation_error=tool.handle_validation_error,
    )


def check_guardable(tool: BaseTool) -> None:
    for method in ("run", "arun"):
        if method in _overrides(type(tool)):
            raise TrajcheckError(
                f"The tool {tool.name!r} has its own {method}() method, so trajcheck cannot stop "
                "it. Put the work in _run() instead, as LangChain asks."
            )


def _overrides(cls: type) -> set[str]:
    return {name for c in cls.__mro__[: cls.__mro__.index(BaseTool)] for name in vars(c)}


# Calling the graph


def graph_input(turn: Any) -> Any:
    return {"messages": [HumanMessage(turn)]} if isinstance(turn, str) else turn


def graph_config(config: Mapping[str, Any] | None, collector: Collector, max_steps: int) -> Any:
    merged = dict(config or {})
    merged["configurable"] = {"thread_id": str(uuid.uuid4())} | dict(
        merged.get("configurable") or {}
    )
    merged["recursion_limit"] = max_steps
    callbacks = merged.get("callbacks")
    if isinstance(callbacks, BaseCallbackManager):
        callbacks = callbacks.copy()
        callbacks.add_handler(collector)
        merged["callbacks"] = callbacks
    else:
        merged["callbacks"] = [*(callbacks or []), collector]
    return merged


def open_pauses(interrupts: Sequence[Any], snapshot: Any) -> list[tuple[str, Any]]:
    """(id, payload) of every pause the graph is waiting at.

    `interrupts` come from the graph's output. The saved state is not enough: up to at least
    LangGraph 1.2.12 it still lists answered pauses, and can look finished while the graph waits.
    """
    if interrupts:
        return [(i.id, i.value) for i in interrupts]
    if snapshot is not None and snapshot.next:
        return [(f"breakpoint:{','.join(snapshot.next)}", {"breakpoint": [*snapshot.next]})]
    return []


def resume_command(values: Mapping[str, Any]) -> Any:
    if any(raw_id.startswith("breakpoint:") for raw_id in values):
        return None  # LangGraph's way to continue from a static breakpoint
    return Command(resume=dict(values))
