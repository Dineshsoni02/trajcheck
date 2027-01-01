"""Stand-ins for risky tools."""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Stub:
    """Made with returns(), calls(), fails() or runs_for_real()."""

    body: Callable[..., Any] | None
    """Gets the arguments the model chose. None means the tool's own body runs."""


def returns(value: Any) -> Stub:
    """The tool gives this result."""
    return Stub(lambda *args, **kwargs: copy.deepcopy(value))


def calls(function: Callable[..., Any]) -> Stub:
    """The tool's arguments go to this function, and its result is the tool's result."""
    return Stub(function)


def fails(error: BaseException) -> Stub:
    """The tool raises this error."""

    def body(*args: Any, **kwargs: Any) -> Any:
        raise error

    return Stub(body)


def runs_for_real() -> Stub:
    """Let the tool's own body run.

    For a tool that pauses inside itself, or a test that checks a real effect in a test database.
    The test then has to make the side effect safe.
    """
    return Stub(None)
