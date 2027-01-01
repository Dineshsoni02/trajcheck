"""langsmith 0.18.5, pytest marker, in the documented dry-run mode (no account)."""

import pytest
from langsmith import testing as t
from recording import SCENARIOS, record, ungated

runs = []


@pytest.mark.langsmith
@pytest.mark.parametrize(("variant", "decision", "ok"), SCENARIOS)
def test_gate(variant, decision, ok):
    rec = record(variant, decision)
    t.log_outputs({"events": rec.events})
    passed = not ungated(rec.events)  # custom check
    t.log_feedback(key="gate", score=passed)
    assert passed is ok


@pytest.mark.langsmith(repetitions=5)
def test_repetitions():
    runs.append(1)


def test_how_often_did_it_repeat():
    print(f"repetitions=5 ran {len(runs)} time(s)")
