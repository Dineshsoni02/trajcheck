"""T-SEED-01 and T-SEED-02. The results are in docs/SEEDED-FAULT-RESULTS.md."""

import random

import pytest
from seeded_fault_runs import RESULTS, fault_table, run_shape
from seeded_faults import SHAPES, Shape
from test_hard_cases import HAS_PER_CALL


def test_T_SEED_01_published_results_are_up_to_date() -> None:
    assert fault_table() in RESULTS.read_text()


@pytest.mark.parametrize("shape", SHAPES, ids=lambda s: s.id)
def test_T_SEED_02_correct_agents(shape: Shape) -> None:
    if shape.id == "C04b" and not HAS_PER_CALL:
        pytest.skip("this langchain release has no interrupt_mode")
    rng = random.Random(1)  # noqa: S311
    assert {run_shape(shape, rng) for _ in range(5)} == {f"gate: {shape.forecast}"}
