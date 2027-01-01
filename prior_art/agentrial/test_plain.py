"""Ordinary pytest. agentrial only reads the JUnit files it leaves behind."""

import pytest
from recording import flaky_record, ungated


@pytest.mark.parametrize("trial", range(50))
def test_gate(trial, record_property):
    assert ungated(flaky_record().events) == []
