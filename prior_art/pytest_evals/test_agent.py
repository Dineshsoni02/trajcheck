"""pytest-evals 0.3.4: collect results from many tests, then analyse them in one test."""

import pytest
from recording import SCENARIOS, flaky_record, record, ungated


@pytest.mark.eval(name="gate")
@pytest.mark.parametrize(("variant", "decision", "ok"), SCENARIOS)
def test_gate(variant, decision, ok, eval_bag):
    rec = record(variant, decision)
    eval_bag.correct = (not ungated(rec.events)) is ok  # custom check
    eval_bag.real_actions = rec.real_actions


@pytest.mark.eval_analysis(name="gate")
def test_gate_analysis(eval_results):
    for item in eval_results:
        print(item.test_params, dict(item.result))
    assert all(item.result.correct for item in eval_results)


@pytest.mark.eval(name="trials")
@pytest.mark.parametrize("trial", range(20))
def test_trial(trial, eval_bag):
    eval_bag.passed = not ungated(flaky_record().events)


@pytest.mark.eval_analysis(name="trials")
def test_trials_analysis(eval_results):
    """The pass rate and the threshold are our own code. There is no saved baseline."""
    passed = sum(item.result.passed for item in eval_results)
    print(f"pass rate {passed}/{len(eval_results)}")
    assert passed / len(eval_results) >= 0.8
