"""The `trajcheck` fixture."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest

from trajcheck.recorder import Recorder

_recorder = pytest.StashKey[Recorder]()


@pytest.fixture
def trajcheck_recorder() -> Recorder:
    """Define this in your conftest.py. It declares the agent's tools once."""
    raise pytest.UsageError(
        "The trajcheck fixture needs to know your tools. Add this to conftest.py:\n\n"
        "@pytest.fixture\n"
        "def trajcheck_recorder():\n"
        "    return Recorder(tools=[...], risky=[...])"
    )


@pytest.fixture
def trajcheck(trajcheck_recorder: Recorder, request: pytest.FixtureRequest) -> Recorder:
    """Your recorder. If the test fails, the last recorded run is shown."""
    trajcheck_recorder.last_run = None
    request.node.stash[_recorder] = trajcheck_recorder
    return trajcheck_recorder


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, Any, Any]:
    report = yield
    recorder = item.stash.get(_recorder, None)
    if report.when == "call" and report.failed and recorder is not None and recorder.last_run:
        report.sections.append(("trajcheck: last recorded run", str(recorder.last_run)))
    return report
