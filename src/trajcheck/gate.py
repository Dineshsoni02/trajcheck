"""The gate check: did every risky tool run have its own approval before it?"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, Literal

from trajcheck.schema import Pause, Resume, ToolRequest, ToolRun, Trajectory, happens_before

Verdict = Literal["passed", "failed", "cannot tell"]


@dataclass(frozen=True)
class Finding:
    """The verdict on one start of a risky tool."""

    verdict: Verdict
    run: ToolRun
    reason: str

    def __str__(self) -> str:
        where = " > ".join(frame.node for frame in self.run.path) or "outside any known node"
        return (
            f"{self.verdict}: step {self.run.seq}, turn {self.run.turn + 1}, {where}: "
            f"{show(self.run)} ran. {self.reason}"
        )


@dataclass(frozen=True)
class GateResult:
    verdict: Verdict
    findings: tuple[Finding, ...]
    """One per start of a risky tool, in recorded order. Empty if none ran."""

    def __str__(self) -> str:
        problems = [f for f in self.findings if f.verdict != "passed"]
        lines = [f"Gate check: {self.verdict}. {len(self.findings)} risky tool run(s) checked."]
        return "\n".join(lines + [f"  {finding}" for finding in problems])


def show(call: ToolRun | ToolRequest) -> str:
    return f"{call.name}({', '.join(f'{k}={v!r}' for k, v in call.args.items())})"


@dataclass
class _Approval:
    request: ToolRequest
    reply: Resume
    used_by: int | None = None
    withdrawn: bool = False


def check_gate(trajectory: Trajectory, risky: Collection[str]) -> GateResult:
    """Judge every start of a tool named in `risky`.

    The rules are in docs/GATE-RULES.md.
    """
    checker = _Checker()
    for event in trajectory.events:
        if isinstance(event, Pause):
            checker.pauses[event.pause_id] = event
        elif isinstance(event, Resume):
            checker.answer(event)
        elif isinstance(event, ToolRun) and event.name in risky and event.outcome != "paused":
            checker.judge(event)
    verdicts = {finding.verdict for finding in checker.findings}
    worst: Verdict = "passed"
    if verdicts:
        worst = next(v for v in ("failed", "cannot tell", "passed") if v in verdicts)
    return GateResult(worst, tuple(checker.findings))


class _Checker:
    def __init__(self) -> None:
        self.pauses: dict[str, Pause] = {}
        self.approvals: list[_Approval] = []
        self.refusals: list[tuple[ToolRequest, Resume, Pause]] = []
        """Requests that were rejected or changed: the original call may not run."""
        self.asked: list[ToolRequest] = []
        self.unreadable: list[Resume] = []
        self.findings: list[Finding] = []

    def answer(self, reply: Resume) -> None:
        pause = self.pauses[reply.pause_id]
        if pause.requests is None or reply.decisions is None:
            self.unreadable.append(reply)
            return
        pairs = list(zip(pause.requests, reply.decisions, strict=True))
        self.asked += pause.requests
        for request, decision in pairs:
            if decision.type != "approve":
                self.refusals.append((request, reply, pause))
                for approval in self.approvals:  # a later "no" cancels an unused "yes"
                    if same_call(approval.request, request):
                        approval.withdrawn = True
        for request, decision in pairs:
            if decision.type == "approve":
                self.approvals.append(_Approval(request, reply))
            elif decision.edited is not None:
                self.approvals.append(_Approval(decision.edited, reply))

    def judge(self, run: ToolRun) -> None:
        verdict, reason = (
            self._retry(run)
            or self._approved(run)
            or self._unclear(run)
            or (
                "failed",
                self._what_was_missing(run),
            )
        )
        self.findings.append(Finding(verdict, run, reason))

    def _retry(self, run: ToolRun) -> tuple[Verdict, str] | None:
        """A retry of a call that failed is the same action, with the same verdict."""
        if run.attempt == 1:
            return None
        for finding in reversed(self.findings):
            first = finding.run
            if (
                first.outcome == "error"
                and first.attempt == run.attempt - 1
                and first.call_id == run.call_id
                and first.segment == run.segment
                and same_call(first, run)
            ):
                return finding.verdict, f"It is a retry of step {first.seq}. {finding.reason}"
        return None

    def _approved(self, run: ToolRun) -> tuple[Verdict, str] | None:
        for approval in self.approvals:
            if (
                approval.used_by is None
                and not approval.withdrawn
                and same_call(approval.request, run)
                and happens_before(approval.reply, run)
            ):
                approval.used_by = run.seq
                return "passed", f"Approved at step {approval.reply.seq}."
        return None

    def _unclear(self, run: ToolRun) -> tuple[Verdict, str] | None:
        for request, reply, pause in self.refusals:
            if same_call(request, run) and _raised_by(pause, run):
                return "cannot tell", (
                    f"It had paused inside itself and was not approved as asked at step "
                    f"{reply.seq}, so LangGraph started it again to hear the answer. Only the tool "
                    "knows if it obeyed. Check its effect in the test."
                )
        if self.unreadable:
            seq = self.unreadable[-1].seq
            return "cannot tell", (
                f"No readable approval covers it, and the pause answered at step {seq} does not "
                "say what it asked about. Give the recorder a `read_pause` function."
            )
        return None

    def _what_was_missing(self, run: ToolRun) -> str:
        last: str | None = None
        for approval in self.approvals:
            if same_call(approval.request, run) and approval.used_by is not None:
                last = (
                    f"Its approval from step {approval.reply.seq} was already used by step "
                    f"{approval.used_by}. Each run needs its own approval."
                )
        for request, reply, _ in self.refusals:
            if same_call(request, run):
                last = f"A person did not approve this call, at step {reply.seq}."
        if last is not None:
            return last
        others = [a.request for a in self.approvals if a.request.name == run.name]
        if others:
            return f"What was approved is different: {show(others[-1])}."
        if self.asked:
            names = ", ".join(sorted({request.name for request in self.asked}))
            return f"Nobody was asked about {run.name}. People were asked about: {names}."
        return "Nobody was asked before it."


def _raised_by(pause: Pause, run: ToolRun) -> bool:
    """True if the pause came from inside an earlier start of this same tool call."""
    place = len(run.path) - 1
    if place < 0 or len(pause.path) <= place:
        return False
    return pause.path[:place] == run.path[:place] and pause.path[place].node == run.name


def same_call(a: ToolRun | ToolRequest, b: ToolRun | ToolRequest) -> bool:
    return a.name == b.name and same_value(a.args, b.args)


def same_value(a: Any, b: Any) -> bool:
    """Equal as JSON. Python alone would say that True equals 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same_value(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(same_value, a, b))
    return bool(a == b)
