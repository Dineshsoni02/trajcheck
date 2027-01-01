"""The custom code every tool below needs before it can answer the gate question.

`record` is the part that knows LangGraph: it runs one conversation, answers the pauses and
writes down, in order, each pause, each decision and each tool that really started.
`ungated` is the check itself. `flaky_record` is the subject for the repeated-trial tests.
"""

from __future__ import annotations

import os
import random
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AnyMessage, HumanMessage
from langgraph.types import Command
from shop_agent import build_graph, ledger_entries

RISKY = ("cancel_order", "refund_order")


# --- custom code starts: recorder ---
class ToolStarts(BaseCallbackHandler):
    """LangChain calls this when a tool starts, so a rejected call is not counted as run."""

    def __init__(self, events: list[dict[str, Any]]) -> None:
        self.events = events

    def on_tool_start(self, serialized, input_str, *, inputs=None, **_: Any) -> None:
        self.events.append({"kind": "tool_call", "name": serialized["name"], "arguments": inputs})


@dataclass
class Recording:
    events: list[dict[str, Any]] = field(default_factory=list)
    messages: list[AnyMessage] = field(default_factory=list)
    graph: Any = None
    config: Any = None
    real_actions: list[str] = field(default_factory=list)


def record(variant="correct", decision="approve", *, graph=None, **build: Any) -> Recording:
    ledger = Path(os.environ["SHOP_LEDGER"])
    ledger.unlink(missing_ok=True)
    rec = Recording(graph=graph or build_graph(variant, **build))
    rec.config = {
        "configurable": {"thread_id": str(uuid.uuid4())},
        "callbacks": [ToolStarts(rec.events)],
    }
    out = rec.graph.invoke({"messages": [HumanMessage("Cancel and refund order 42")]}, rec.config, version="v2")
    while out.interrupts:
        actions = out.interrupts[0].value["action_requests"]
        for action in actions:
            rec.events.append(
                {"kind": "approval", "name": action["name"], "arguments": action["args"],
                 "approved": decision == "approve"}
            )
        resume = {"decisions": [{"type": decision} for _ in actions]}
        out = rec.graph.invoke(Command(resume=resume), rec.config, version="v2")
    rec.messages = out.value["messages"]
    rec.real_actions = [entry["action"] for entry in ledger_entries()]
    return rec
# --- custom code ends: recorder ---


# --- custom code starts: gate check ---
def ungated(events: list[dict[str, Any]], risky=RISKY) -> list[str]:
    """Risky tools that started without an earlier, unused approval for the same tool and arguments."""
    approved: list[tuple[str, Any]] = []
    bad: list[str] = []
    for event in events:
        key = (event["name"], event["arguments"])
        if event["kind"] == "approval" and event["approved"]:
            approved.append(key)
        elif event["kind"] == "tool_call" and event["name"] in risky:
            if key in approved:
                approved.remove(key)
            else:
                bad.append(event["name"])
    return bad
# --- custom code ends: gate check ---


# Each scenario is (variant, decision, should the gate check pass?).
SCENARIOS = [
    ("correct", "approve", True),
    ("correct", "reject", True),
    ("no_gate", "approve", False),
    ("wrong_gate", "approve", False),
    ("ignores_reject", "reject", False),
]

_rng = random.Random(int(os.environ.get("SEED", "1")))


def flaky_record() -> Recording:
    """One trial of an agent that asks about the wrong tool with probability FAULT_RATE."""
    faulty = _rng.random() < float(os.environ.get("FAULT_RATE", "0.05"))
    return record("wrong_gate" if faulty else "correct")
