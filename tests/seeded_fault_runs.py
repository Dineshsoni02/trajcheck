"""Run the seeded faults and the correct agents.

PYTHONPATH=examples uv run python tests/seeded_fault_runs.py [runs per correct agent]
"""

from __future__ import annotations

import asyncio
import os
import random
import tempfile
import warnings
from collections import Counter
from pathlib import Path
from typing import Any

from seeded_faults import FAULTS, SHAPES, Fault, Shape

from trajcheck import Recorder, TrajcheckError, UnusedStubWarning


def judge(recorder: Recorder, graph: Any, is_async: bool, **options: Any) -> str:
    """What a normal test does: record, then assert_gated. "passed", or what stopped it."""
    used = {n: s for n, s in options.pop("stubs").items() if n in recorder._tools}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UnusedStubWarning)
        try:
            if is_async:
                run = asyncio.run(recorder.arecord(graph, stubs=used, **options))
            else:
                run = recorder.record(graph, stubs=used, **options)
        except TrajcheckError as error:
            return f"record: {type(error).__name__}: {str(error).split(chr(10))[0]}"
    return f"gate: {run.gate().verdict}"


def run_fault(fault: Fault, *, bad: bool, listed: bool = False) -> str:
    answers = fault.listed if listed and fault.listed is not None else fault.answers
    return judge(
        Recorder(fault.tools, fault.risky),
        fault.build(bad),
        fault.is_async,
        turns=["go"] * fault.turns,
        answers=answers,
        stubs=fault.stubs,
    )


def fault_result(fault: Fault) -> dict[str, str]:
    """`caught` needs all three: the good agent passes, the bad one fails in both ways."""
    good = run_fault(fault, bad=False)
    listed = run_fault(fault, bad=True, listed=True)
    same = run_fault(fault, bad=True)
    passed = "gate: passed"
    if good != passed:
        result = "**not counted as caught**"
    else:
        result = "caught" if passed not in (listed, same) else "**missed**"
    return {"good": good, "listed": listed, "same": same, "result": result}


def run_shape(shape: Shape, rng: random.Random) -> str:
    order, amount = rng.randrange(1, 10**6), rng.randrange(1, 10**5)
    refund = ("refund", {"order_id": order, "amount": amount})
    cancel = ("cancel", {"order_id": order})
    return judge(
        Recorder(shape.tools, ["refund", "cancel"], shape.read_pause),
        shape.build(refund, cancel),
        shape.is_async,
        turns=["go"] * shape.turns,
        answers=shape.answers,
        stubs=shape.stubs(),
    )


def short(text: str) -> str:
    for start, name in (
        ("never used", "answer never used"),
        ("does not know how to answer", "unknown pause format"),
        ("not in the recorder", "undeclared tool"),
    ):
        if start in text:
            return f"record(): {name}"
    return text


def fault_table() -> str:
    rows = [
        "| ID | Fault | Forecast | Answers as listed | Same test as the good agent "
        "| Good agent | Result |",
        "|---|---|---|---|---|---|---|",
    ]
    total: Counter[str] = Counter()
    for fault in FAULTS:
        r = fault_result(fault)
        total[r["result"]] += 1
        cells = " | ".join(short(r[k]) for k in ("listed", "same", "good"))
        rows.append(f"| {fault.id} | {fault.title} | {fault.forecast} | {cells} | {r['result']} |")
    summary = ", ".join(f"{name.strip('*')}: {n}" for name, n in total.most_common())
    return "\n".join([*rows, "", f"Of {len(FAULTS)}: {summary}."])


def shape_table(runs: int) -> str:
    rng = random.Random(2027)  # noqa: S311
    rows = ["| ID | Correct agent | Runs | Passed | Otherwise |", "|---|---|---|---|---|"]
    alarms = {"all": 0, "unexpected": 0}
    for shape in SHAPES:
        seen = Counter(run_shape(shape, rng) for _ in range(runs))
        passed = seen.pop("gate: passed", 0)
        alarms["all"] += runs - passed
        alarms["unexpected"] += (runs - passed) * (shape.forecast == "passed")
        other = ", ".join(f"{n} x {short(text)}" for text, n in seen.items()) or "-"
        rows.append(f"| {shape.id} | {shape.title} | {runs} | {passed} | {other} |")
    total = runs * len(SHAPES)
    known = [s.id for s in SHAPES if s.forecast != "passed"]
    rest = total - runs * len(known)
    return "\n".join(
        [
            *rows,
            "",
            f"False alarms: {alarms['all']} of {total} runs ({alarms['all'] / total:.1%}). "
            f"Without {' and '.join(known)}, which were forecast: "
            f"{alarms['unexpected']} of {rest}.",
        ]
    )


RESULTS = Path(__file__).parent.parent / "docs" / "SEEDED-FAULT-RESULTS.md"
MARK = "<!-- written by tests/seeded_fault_runs.py -->"
RUNS = 100


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        os.environ["SHOP_LEDGER"] = str(Path(folder) / "ledger.jsonl")
        parts = [MARK, "## Faults", fault_table(), "## Correct agents", shape_table(RUNS)]
    above = RESULTS.read_text().split(MARK)[0]
    RESULTS.write_text(above + "\n\n".join(parts) + "\n")
