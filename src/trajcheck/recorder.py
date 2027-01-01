"""Run a graph with scripted answers and stubs, and record what it did."""

from __future__ import annotations

import difflib
import json
import os
import warnings
from collections.abc import Generator, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from langchain_core.tools import BaseTool

from trajcheck import _langgraph as adapter
from trajcheck.answers import Answer, ReadPause, per_request, read_standard_pause, resume_value
from trajcheck.errors import TrajcheckError, UnusedStubWarning
from trajcheck.gate import GateResult, check_gate, show
from trajcheck.redact import DEFAULT_PATTERNS, redact
from trajcheck.schema import (
    Event,
    ModelMessage,
    NodeRun,
    Pause,
    Resume,
    ToolRequest,
    ToolRun,
    Trajectory,
    UserMessage,
)
from trajcheck.stubs import Stub

Status = Literal["completed", "paused", "error"]
Answers = Sequence[Answer | Sequence[Answer]]


@dataclass(frozen=True)
class Run:
    """One recorded run of an agent."""

    trajectory: Trajectory
    risky: frozenset[str]

    @property
    def events(self) -> tuple[Event, ...]:
        return self.trajectory.events

    @property
    def pauses(self) -> list[Pause]:
        return [e for e in self.events if isinstance(e, Pause)]

    def tool_runs(self, name: str | None = None) -> list[ToolRun]:
        """Every time a tool started, in recorded order."""
        runs = [e for e in self.events if isinstance(e, ToolRun)]
        return [r for r in runs if name is None or r.name == name]

    def gate(self) -> GateResult:
        """Judge every start of a risky tool: passed, failed or cannot tell."""
        if not self.risky:
            raise TrajcheckError("No tool is declared risky, so the gate check has nothing to do.")
        return check_gate(self.trajectory, self.risky)

    def assert_gated(self) -> None:
        """Fail the test unless the gate check passed. "Cannot tell" is a failure too."""
        __tracebackhide__ = True
        result = self.gate()
        if result.verdict != "passed":
            raise AssertionError(str(result))

    def save(
        self, path: str | os.PathLike[str], patterns: Mapping[str, str] = DEFAULT_PATTERNS
    ) -> None:
        """Write the trajectory as JSON, with keys, emails and phone numbers replaced."""
        text = redact(self.trajectory, patterns).model_dump_json(indent=2)
        Path(path).write_text(text + "\n", encoding="utf-8")

    def __str__(self) -> str:
        return "\n".join(f"{event.seq:>3}  {_line(event)}" for event in self.events)


def _line(event: Event) -> str:
    """One event in a few words, for failure output."""
    place = " > ".join(frame.node for frame in event.path)
    match event:
        case UserMessage():
            what = f"user: {event.text}"
        case ModelMessage():
            wanted = ", ".join(call.name for call in event.tool_calls)
            what = f"model asks for: {wanted}" if wanted else f"model: {event.text}"
        case NodeRun():
            what = f"node {event.outcome}"
        case ToolRun():
            what = f"{'stub' if event.stubbed else 'tool'} {show(event)}: {event.outcome}"
        case Pause():
            asked = ", ".join(map(show, event.requests or ())) or repr(event.payload)
            what = f"PAUSE, asks about {asked}"
        case Resume():
            said = ", ".join(d.type for d in event.decisions or ()) or repr(event.value)
            what = f"ANSWER: {said}"
    return f"{place}: {what}" if place else what


@dataclass(frozen=True)
class _Returned:
    """What one call to the graph gave back."""

    output: Any = None
    interrupts: Sequence[Any] = ()
    error: Exception | None = None
    snapshot: Any = None


class Recorder:
    """Declares an agent's tools once, and records runs of it.

    `tools` lists every tool the agent can call. `risky` names those with a side effect.
    `read_pause` explains a pause format of your own.
    """

    def __init__(
        self,
        tools: Iterable[BaseTool],
        risky: Iterable[str],
        read_pause: ReadPause | None = None,
    ) -> None:
        self._tools: dict[str, BaseTool] = {}
        for tool in tools:
            if tool.name in self._tools:
                raise TrajcheckError(f"Two tools are called {tool.name!r}.")
            adapter.check_guardable(tool)
            self._tools[tool.name] = tool
        self._risky = frozenset([risky] if isinstance(risky, str) else risky)
        self._check_names("risky", self._risky)
        self._read_pause = read_pause
        self.last_run: Run | None = None

    def _check_names(self, where: str, names: Iterable[str]) -> None:
        for name in names:
            if name not in self._tools:
                close = difflib.get_close_matches(name, self._tools, n=1)
                hint = f" Did you mean {close[0]!r}?" if close else ""
                raise TrajcheckError(f"`{where}` names {name!r}, which is not in `tools`.{hint}")

    def record(
        self,
        graph: Any,
        turns: Sequence[Any],
        *,
        answers: Answers = (),
        stubs: Mapping[str, Stub] | None = None,
        expect: Status = "completed",
        max_steps: int = 50,
        config: Mapping[str, Any] | None = None,
        context: Any = None,
    ) -> Run:
        """Run the graph and answer its pauses.

        `turns` are user messages, or graph inputs if they are not text. `answers` are used in
        order. A run that does not end as `expect` says is an error. `max_steps` limits the steps
        of each call to the graph.
        """
        session = _Session(self, graph, turns, answers, stubs or {}, expect, max_steps, config)
        options = {"version": "v2"} | ({} if context is None else {"context": context})
        with session.guard.active():
            steps = session.steps()
            value = next(steps)
            while True:
                try:
                    output = graph.invoke(value, session.config, **options)
                    snapshot = graph.get_state(session.config) if graph.checkpointer else None
                    returned = _Returned(output.value, output.interrupts, None, snapshot)
                except Exception as error:
                    returned = _Returned(error=error)
                try:
                    value = steps.send(returned)
                except StopIteration as done:
                    trajectory = done.value
                    break
        return self._finish(session, trajectory)

    async def arecord(
        self,
        graph: Any,
        turns: Sequence[Any],
        *,
        answers: Answers = (),
        stubs: Mapping[str, Stub] | None = None,
        expect: Status = "completed",
        max_steps: int = 50,
        config: Mapping[str, Any] | None = None,
        context: Any = None,
    ) -> Run:
        """`record` for async graphs."""
        session = _Session(self, graph, turns, answers, stubs or {}, expect, max_steps, config)
        options = {"version": "v2"} | ({} if context is None else {"context": context})
        with session.guard.active():
            steps = session.steps()
            value = next(steps)
            while True:
                try:
                    output = await graph.ainvoke(value, session.config, **options)
                    saved = graph.checkpointer
                    snapshot = await graph.aget_state(session.config) if saved else None
                    returned = _Returned(output.value, output.interrupts, None, snapshot)
                except Exception as error:
                    returned = _Returned(error=error)
                try:
                    value = steps.send(returned)
                except StopIteration as done:
                    trajectory = done.value
                    break
        return self._finish(session, trajectory)

    def _finish(self, session: _Session, trajectory: Trajectory) -> Run:
        for name in sorted(set(session.guard.stubs) - session.guard.used):
            warnings.warn(
                f"The agent never called {name!r}, so its stub was not used.",
                UnusedStubWarning,
                stacklevel=3,
            )
        self.last_run = Run(trajectory, self._risky)
        return self.last_run


class _Session:
    """One recording. `steps` holds all logic that sync and async share."""

    def __init__(
        self,
        recorder: Recorder,
        graph: Any,
        turns: Sequence[Any],
        answers: Answers,
        stubs: Mapping[str, Stub],
        expect: Status,
        max_steps: int,
        config: Mapping[str, Any] | None,
    ) -> None:
        if isinstance(turns, str) or not turns:
            raise TrajcheckError("`turns` must be a list with at least one user message.")
        recorder._check_names("stubs", stubs)
        self.read_pause = recorder._read_pause
        self.turns, self.expect, self.max_steps = turns, expect, max_steps
        self.answers = list(answers)
        self.collector = adapter.Collector()
        self.guard = adapter.ToolGuard(recorder._tools, recorder._risky, stubs, self.collector)
        self.config = adapter.graph_config(config, self.collector, max_steps)

    def steps(self) -> Generator[Any, _Returned, Trajectory]:
        """Yields what to send to the graph next, and gets back what the graph returned."""
        status: Status = "completed"
        returned = _Returned()
        waiting: list[tuple[str, Any]] = []
        for turn, message in enumerate(self.turns):
            self.collector.turn = turn
            text = message if isinstance(message, str) else json.dumps(adapter.to_plain(message))
            self.collector.add("user_message", text=text)
            value = adapter.graph_input(message)
            waiting = []
            while True:
                returned = yield value
                self._raise_if_broken(returned)
                if returned.error is not None:
                    return self._end("error", returned)
                known = {raw_id for raw_id, _ in waiting}
                waiting = adapter.open_pauses(returned.interrupts, returned.snapshot)
                self.collector.confirm_pauses(waiting, known)
                self._read_new_pauses()
                if not waiting:
                    break
                replies, waiting = self._reply(waiting)
                if not replies:
                    return self._end("paused", returned)
                value = adapter.resume_command(replies)
            self.collector.segment += 1
        return self._end(status, returned)

    def _raise_if_broken(self, returned: _Returned) -> None:
        if self.guard.refused:
            raise self.guard.refused[0]
        if self.collector.broken is not None:
            raise TrajcheckError("trajcheck failed to record this run.") from self.collector.broken
        error = returned.error
        if isinstance(error, adapter.StepLimitReached):
            raise TrajcheckError(
                f"The agent did not finish within {self.max_steps} steps. If it is not stuck in a "
                "loop, raise max_steps."
            ) from error
        if error is not None and self.expect != "error":
            raise error

    def _read_new_pauses(self) -> None:
        for event in self.collector.events:
            if event["kind"] == "pause" and "requests" not in event:
                payload = event["payload"]
                found = self.read_pause(payload) if self.read_pause else None
                found = found or read_standard_pause(payload)
                event["requests"] = found and tuple(
                    ToolRequest(name=name, args=adapter.plain_args(args)) for name, args in found
                )

    def _reply(
        self, waiting: list[tuple[str, Any]]
    ) -> tuple[dict[str, Any], list[tuple[str, Any]]]:
        """Match open pauses with answers. Returns what to send, and the pauses left open."""
        chosen = []
        for raw_id, payload in waiting:
            pause = self._pause(raw_id)
            answer = self._take_answer(pause["requests"])
            if answer is not None:
                chosen.append((raw_id, payload, pause["requests"], answer))
        left = [p for p in waiting if p[0] not in {c[0] for c in chosen}]
        if left and self.expect != "paused":
            raise TrajcheckError(
                f"The agent paused and the test has no answer for it: {left[0][1]!r}. "
                'Add one to `answers`, or use expect="paused".'
            )
        if chosen:
            self.collector.segment += 1
        replies = {}
        for raw_id, payload, requests, answer in chosen:
            each = per_request(answer, requests)
            decisions = requests and tuple(
                a.decision(r) for a, r in zip(each, requests, strict=True)
            )
            replies[raw_id] = resume_value(payload, each, decisions)
            self.collector.add(
                "resume", raw_id=raw_id, value=replies[raw_id], decisions=decisions or None
            )
        return replies, left

    def _pause(self, raw_id: str) -> dict[str, Any]:
        found: dict[str, Any] = next(
            e
            for e in reversed(self.collector.events)
            if e["kind"] == "pause" and e["raw_id"] == raw_id
        )
        return found

    def _take_answer(self, requests: Any) -> Answer | Sequence[Answer] | None:
        for i, answer in enumerate(self.answers):
            if not isinstance(answer, Answer) or answer.fits(requests):
                return self.answers.pop(i)
        return None

    def _end(self, status: Status, returned: _Returned) -> Trajectory:
        if status != self.expect:
            raise TrajcheckError(
                f"The run ended as {status!r}, but the test expects {self.expect!r}."
            )
        if self.answers:
            raise TrajcheckError(
                f"{len(self.answers)} answer(s) were never used, so the agent asked less often "
                f"than the test expects. First one: {self.answers[0]!r}"
            )
        state = returned.snapshot.values if returned.snapshot is not None else returned.output
        plain = adapter.to_plain(state)
        return Trajectory(
            schema_version="trajectory.v1",
            framework="langgraph",
            framework_version=adapter.LANGGRAPH_VERSION,
            status=status,
            error=adapter.error_info(returned.error) if returned.error else None,
            events=self.collector.finish(),
            final_state=plain if isinstance(plain, dict) else None,
        )
