"""How much time recording adds to one run.

PYTHONPATH=examples uv run python tests/overhead.py
"""

from __future__ import annotations

import asyncio
import os
import statistics
import time
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

from langchain_core.messages import HumanMessage
from langgraph.types import Command
from seeded_faults import REFUND, TOOLS, gated, gated_async, go, only

from trajcheck import Recorder, approve, returns

LOOKUP = ("lookup", {"order_id": 1})
START = {"messages": [HumanMessage("go")]}
YES: Any = Command(resume={"decisions": [{"type": "approve"}]})
STUBS = {"refund": returns("ok"), "cancel": returns("ok")}
RUNS, WARM_UP = 300, 20


def many_lookups() -> Any:
    def body() -> None:
        for i in range(50):
            go(LOOKUP, f"c{i}")

    return only(body)


def plain(graph: Any, pauses: bool, is_async: bool) -> None:
    """What a test without trajcheck does: run, answer the pause, read the state."""
    config = {"configurable": {"thread_id": "1"}}

    async def run() -> None:
        await graph.ainvoke(START, config, version="v2")
        await graph.ainvoke(YES, config, version="v2")
        await graph.aget_state(config)

    if is_async:
        asyncio.run(run())
        return
    graph.invoke(START, config, version="v2")
    if pauses:
        graph.invoke(YES, config, version="v2")
    graph.get_state(config)


def recorded(graph: Any, pauses: bool, is_async: bool) -> None:
    recorder = Recorder(TOOLS, ["refund", "cancel"])
    answers = [approve()] if pauses else []
    stubs = {"refund": STUBS["refund"]} if pauses else {}
    if is_async:
        run = asyncio.run(recorder.arecord(graph, ["go"], answers=answers, stubs=stubs))
    else:
        run = recorder.record(graph, ["go"], answers=answers, stubs=stubs)
    run.assert_gated()


Times = tuple[float, float]
"""Wall time and processor time in milliseconds."""


def measure(function: Callable[..., None], graph: Any, *args: Any) -> Times:
    wall, processor = time.perf_counter(), time.process_time()
    function(graph, *args)
    return (time.perf_counter() - wall) * 1000, (time.process_time() - processor) * 1000


def main() -> None:
    agents: list[tuple[str, Callable[[], Any], bool, bool]] = [
        ("One approved call", lambda: gated(REFUND), True, False),
        ("One approved call, async", lambda: gated_async(REFUND), True, True),
        ("50 harmless calls, no pause", many_lookups, False, False),
    ]
    print(
        f"Medians of {RUNS} runs. 1-minute load average at the start: {os.getloadavg()[0]:.0f}.\n"
    )
    print("| Agent | Plain, wall | Recorded, wall | Added, wall | Added, wall, p95 | Added, CPU |")
    print("|---|---|---|---|---|---|")
    for name, build, pauses, is_async in agents:
        plain_times: list[Times] = []
        recorded_times: list[Times] = []
        for i in range(WARM_UP + RUNS):
            pair = [(plain, plain_times), (recorded, recorded_times)]
            for function, times in pair if i % 2 else pair[::-1]:
                times.append(measure(function, build(), pauses, is_async))
        both = list(zip(plain_times, recorded_times, strict=True))[WARM_UP:]
        wall = [r[0] - p[0] for p, r in both]
        cells = [
            statistics.median(p[0] for p, _ in both),
            statistics.median(r[0] for _, r in both),
            statistics.median(wall),
            statistics.quantiles(wall, n=20)[-1],
            statistics.median(r[1] - p[1] for p, r in both),
        ]
        print(f"| {name} | " + " | ".join(f"{c:.1f} ms" for c in cells) + " |")


if __name__ == "__main__":
    with patch("seeded_faults.act", lambda *args: "ok"):  # the plain run must not write a file
        main()
