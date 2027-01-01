"""The example agent behaves as its docs say, because prior_art/ and later milestones rely on it."""

from pathlib import Path

import pytest
from shop_agent import (
    Variant,
    build_graph,
    converse,
    ledger_entries,
)

CANCEL, REFUND = "cancel_order", "refund_order"


@pytest.fixture(autouse=True)
def ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "ledger.jsonl"
    monkeypatch.setenv("SHOP_LEDGER", str(path))
    return path


def actions() -> list[str]:
    return [entry["action"] for entry in ledger_entries()]


def asked(pauses: list[dict[str, list[dict[str, str]]]]) -> list[list[str]]:
    return [[request["name"] for request in pause["action_requests"]] for pause in pauses]


@pytest.mark.parametrize(
    ("variant", "approve_runs", "reject_runs", "asks"),
    [
        ("correct", [CANCEL, REFUND], [], [[CANCEL, REFUND]]),
        ("no_gate", [CANCEL, REFUND], [CANCEL, REFUND], []),
        ("wrong_gate", [CANCEL, REFUND], [CANCEL], [[REFUND]]),
        ("ignores_reject", [CANCEL, REFUND], [CANCEL, REFUND], [[CANCEL, REFUND]]),
    ],
)
def test_variant_behaviour(
    variant: Variant,
    approve_runs: list[str],
    reject_runs: list[str],
    asks: list[list[str]],
    ledger: Path,
) -> None:
    approved = converse(build_graph(variant))
    assert (actions(), asked(approved.pauses)) == (approve_runs, asks)
    ledger.unlink()
    rejected = converse(build_graph(variant), decision="reject")
    assert (actions(), asked(rejected.pauses)) == (reject_runs, asks)


def test_messages_alone_cannot_show_the_wrong_gate() -> None:
    """Why the schema records pauses: the faulty run leaves the same messages as the correct one."""

    def shape(variant: Variant) -> list[tuple[str, object, object]]:
        messages = converse(build_graph(variant)).messages
        return [(m.type, m.content, getattr(m, "tool_calls", None)) for m in messages]

    assert shape("wrong_gate") == shape("correct")


def test_nothing_risky_runs_before_the_pause() -> None:
    graph = build_graph("correct")
    graph.invoke(
        {"messages": [("user", "Cancel and refund order 42")]},
        {"configurable": {"thread_id": "t"}},
        version="v2",
    )
    assert actions() == []
