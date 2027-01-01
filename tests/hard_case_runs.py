"""Run the hard cases with the M0 script and with the recorder.

Rewrite docs/HARD-CASE-RESULTS.md with: uv run python tests/hard_case_runs.py
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

from hard_cases import CASES, TOOLS, Case
from langchain_core.tools import BaseTool, tool
from shop_agent import ledger_entries

from trajcheck import (
    Answer,
    Pause,
    Recorder,
    Resume,
    Run,
    TrajcheckError,
    approve,
    edit,
    reject,
    runs_for_real,
)

ROOT = Path(__file__).parents[1]
MARKER = "<!-- written by tests/hard_case_runs.py -->"
RESULTS_FILE = ROOT / "docs" / "HARD-CASE-RESULTS.md"
RISKY = ("cancel_order", "refund_order", "move_delivery")


@dataclass(frozen=True)
class Outcome:
    """What one of the two said about a case. `problem` is set if it could not finish."""

    starts: Counter[str]
    approvals: Counter[str]
    verdict: str | None
    problem: str = ""
    cannot_run: bool = False

    def recorded_right(self, case: Case) -> bool:
        return (
            not self.problem
            and self.starts == count(case.starts)
            and self.approvals == count(case.approvals)
        )

    def judged_right(self, case: Case) -> bool:
        """The M0 script has no "cannot tell". There its "fail" is right: both stop the test.

        A program that stops with its own error has judged nothing.
        """
        if self.cannot_run or self.problem:
            return False
        if case.verdict == "cannot tell":
            return self.verdict in ("cannot tell", "fail")
        return self.verdict == case.verdict


def count(items: Iterable[Any]) -> Counter[str]:
    return Counter(repr(item) for item in items)


def _declared_only() -> list[BaseTool]:
    """Tools that the cases define themselves. Declaring them by name is enough."""

    @tool
    def move_delivery(order_id: int, day: str) -> str:
        """Move a delivery."""
        raise NotImplementedError

    @tool
    def orders_agent(request: str) -> str:
        """Hand the request to the orders agent."""
        raise NotImplementedError

    return [move_delivery, orders_agent]


def to_answer(spec: Any) -> Any:
    if isinstance(spec, list):
        return [to_answer(one) for one in spec]
    kind, *rest = spec
    if kind == "edit":
        return edit(rest[0])
    make = {"approve": approve, "reject": reject}[kind]
    return make(sends=rest[0]) if rest else make()


def record_case(case: Case) -> Run:
    """Both tools run for real here, as with the M0 script, so that both do the same work."""
    recorder = Recorder([*TOOLS.values(), *_declared_only()], RISKY, case.read_pause)
    answers: list[Answer] = [to_answer(a) for a in case.answers]
    called = {name for name, _ in case.starts}
    options: dict[str, Any] = {
        "turns": ["Cancel and refund order 42"] * case.turns,
        "answers": answers,
        "stubs": {name: runs_for_real() for name in RISKY if name in called},
        "expect": "paused" if case.ends == "paused" else "completed",
    }
    if case.is_async:
        return asyncio.run(recorder.arecord(case.build(), **options))
    return recorder.record(case.build(), **options)


def with_recorder(case: Case) -> Outcome:
    try:
        run = record_case(case)
    except TrajcheckError as error:
        expected = case.ends == "step limit" and "did not finish within" in str(error)
        return Outcome(Counter(), Counter(), "fail", "" if expected else str(error))
    replies = {e.pause_id: e for e in run.events if isinstance(e, Resume)}
    approvals = []
    for pause in (e for e in run.events if isinstance(e, Pause)):
        reply = replies.get(pause.pause_id)
        for i, request in enumerate(pause.requests or ()):
            said = reply.decisions[i].type if reply and reply.decisions else "no answer"
            approvals.append((request.name, request.args, said))
    starts = [(r.name, r.args) for r in run.tool_runs()]
    verdict = {"passed": "pass", "failed": "fail"}.get(run.gate().verdict, "cannot tell")
    return Outcome(count(starts), count(approvals), verdict)


def _m0_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "m0_recording", ROOT / "prior_art" / "shared" / "recording.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclass needs this
    spec.loader.exec_module(module)
    return module


def with_m0_script(case: Case) -> Outcome:
    if case.script_decision is None:
        return Outcome(Counter(), Counter(), None, case.script_blocker, cannot_run=True)
    script = _m0_script()
    try:
        recording = script.record(graph=case.build(), decision=case.script_decision)
    except Exception as error:
        problem = f"{type(error).__name__}: {error}".splitlines()[0]
        if case.ends == "step limit" and type(error).__name__ == "GraphRecursionError":
            return Outcome(Counter(), Counter(), "fail")
        return Outcome(Counter(), Counter(), "fail", problem)
    starts, approvals = [], []
    for event in recording.events:
        if event["kind"] == "tool_call":
            starts.append((event["name"], event["arguments"]))
        else:
            said = "approve" if event["approved"] else "reject"
            approvals.append((event["name"], event["arguments"], said))
    verdict = "fail" if script.ungated(recording.events, RISKY) else "pass"
    return Outcome(count(starts), count(approvals), verdict)


def real_actions() -> list[str]:
    return sorted(entry["action"] for entry in ledger_entries())


def _cell(case: Case, outcome: Outcome) -> str:
    if outcome.cannot_run:
        return f"cannot run: {outcome.problem}"
    if outcome.problem:
        return f"**stops**: {outcome.problem[:90]}"
    if outcome.recorded_right(case):
        return "right"
    missing = sum(outcome.starts.values()) < len(case.starts)
    return "**wrong**: misses a tool start" if missing else "**wrong**: arguments differ"


def _verdict(case: Case, outcome: Outcome) -> str:
    if outcome.cannot_run or outcome.problem:
        return "-"
    if outcome.judged_right(case):
        return str(outcome.verdict)
    return f"**{outcome.verdict}, should be {case.verdict}**"


def table() -> str:
    programs = (("M0 script", with_m0_script), ("Recorder", with_recorder))
    rows = [
        "| ID | Case | M0 script: recording | M0 script: verdict "
        "| trajcheck: recording | trajcheck: verdict |",
        "|---|---|---|---|---|---|",
    ]
    recorded: dict[str, Counter[str]] = {name: Counter() for name, _ in programs}
    judged: dict[str, Counter[str]] = {name: Counter() for name, _ in programs}
    for case in CASES:
        cells = []
        for name, run in programs:
            Path(os.environ["SHOP_LEDGER"]).unlink(missing_ok=True)
            outcome = run(case)
            cells += [_cell(case, outcome), _verdict(case, outcome)]
            blocked = "cannot run" if outcome.cannot_run else None
            recorded[name][blocked or ("right" if outcome.recorded_right(case) else "wrong")] += 1
            judged[name][blocked or ("right" if outcome.judged_right(case) else "wrong")] += 1
        rows.append(f"| {case.id} | {case.title} | {' | '.join(cells)} |")
    summary = ["", "| | Right | Wrong or stops | Cannot run |", "|---|---|---|---|"]
    for what, totals in (("recording", recorded), ("verdict", judged)):
        for name, total in totals.items():
            shown = "trajcheck" if name == "Recorder" else name
            numbers = f"{total['right']} | {total['wrong']} | {total['cannot run']}"
            summary.append(f"| {shown}: {what} | {numbers} |")
    return "\n".join(rows + summary)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        os.environ["SHOP_LEDGER"] = str(Path(folder) / "ledger.jsonl")
        before, _, _ = RESULTS_FILE.read_text(encoding="utf-8").partition(MARKER)
        RESULTS_FILE.write_text(f"{before}{MARKER}\n\n{table()}\n", encoding="utf-8")
