from inspect import signature
from pathlib import Path

import pytest
from hard_case_runs import RESULTS_FILE, real_actions, record_case, table, with_recorder
from hard_cases import CASES, Case
from hard_cases import table as case_table
from langchain.agents.middleware import HumanInTheLoopMiddleware

from trajcheck import TrajcheckError

DOCS = Path(__file__).parents[1] / "docs"

# Older langchain releases, which the older LangGraph releases need, do not have this mode.
HAS_PER_CALL = "interrupt_mode" in signature(HumanInTheLoopMiddleware).parameters


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.id)
def test_T_HARD_01_recorder_on(case: Case) -> None:
    if case.id == "H07" and not HAS_PER_CALL:
        pytest.skip("this langchain release has no interrupt_mode")
    outcome = with_recorder(case)
    assert outcome.recorded_right(case), outcome
    assert outcome.verdict == case.verdict
    assert real_actions() == sorted(case.actions)
    if case.ends == "step limit":
        with pytest.raises(TrajcheckError):
            record_case(case)
    else:
        run = record_case(case)
        assert run.trajectory.status == case.ends
        assert bool(run.pauses) == bool(case.answers or case.ends == "paused")


@pytest.mark.skipif(not HAS_PER_CALL, reason="the table needs every case")
def test_T_HARD_01_published_tables_are_current() -> None:
    assert case_table() in (DOCS / "HARD-CASES.md").read_text(encoding="utf-8")
    assert table() in RESULTS_FILE.read_text(encoding="utf-8")
