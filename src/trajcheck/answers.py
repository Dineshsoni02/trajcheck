"""Scripted answers to pauses, and the reading and writing of pause payloads."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from trajcheck.errors import TrajcheckError
from trajcheck.schema import Decision, ToolRequest

ReadPause = Callable[[Any], Sequence[tuple[str, dict[str, Any]]] | None]
"""Given a pause payload, the (tool name, arguments) pairs it asks about, or None if unclear."""


class _Unset:
    def __repr__(self) -> str:
        return "<not set>"


_UNSET = _Unset()


@dataclass(frozen=True)
class Answer:
    """What a person says to one pause. Made with approve(), edit() or reject()."""

    type: Literal["approve", "edit", "reject"]
    tool: str | None = None
    args: dict[str, Any] | None = None
    message: str | None = None
    sends: Any = _UNSET

    def fits(self, requests: Sequence[ToolRequest] | None) -> bool:
        return self.tool is None or any(r.name == self.tool for r in requests or ())

    def decision(self, request: ToolRequest) -> Decision:
        edited = None
        if self.type == "edit":
            edited = ToolRequest(name=request.name, args=self.args or {})
        return Decision(type=self.type, edited=edited, message=self.message)


def approve(tool: str | None = None, *, sends: Any = _UNSET) -> Answer:
    """Say yes. `tool` picks the pause that asks about that tool.

    `sends` is the value the graph gets back from `interrupt()`. It is needed only if the pause
    does not use the format of LangChain's approval middleware.
    """
    return Answer("approve", tool, sends=sends)


def edit(args: dict[str, Any], tool: str | None = None, *, sends: Any = _UNSET) -> Answer:
    """Say yes, but with these arguments instead."""
    return Answer("edit", tool, args=args, sends=sends)


def reject(tool: str | None = None, *, message: str | None = None, sends: Any = _UNSET) -> Answer:
    """Say no."""
    return Answer("reject", tool, message=message, sends=sends)


def read_standard_pause(payload: Any) -> list[tuple[str, dict[str, Any]]] | None:
    """Read both payload formats of LangChain's HumanInTheLoopMiddleware."""
    if not isinstance(payload, dict):
        return None
    if payload.get("type") == "tool_approval":
        found = [payload]
    else:
        found = payload.get("action_requests") or []
    try:
        return [(str(item["name"]), dict(item["args"])) for item in found] or None
    except (KeyError, TypeError, ValueError):
        return None


def per_request(
    answer: Answer | Sequence[Answer], requests: Sequence[ToolRequest] | None
) -> list[Answer]:
    """One answer for each call the pause asks about."""
    if requests is None:
        if isinstance(answer, Answer):
            return [answer]
        raise TrajcheckError("This pause does not say what it asks about, so give one answer.")
    if isinstance(answer, Answer):
        if answer.type == "edit" and len(requests) > 1:
            names = ", ".join(r.name for r in requests)
            raise TrajcheckError(f"One pause asks about {names}. Give a list with one answer each.")
        return [answer] * len(requests)
    if len(answer) != len(requests):
        raise TrajcheckError(f"{len(answer)} answers for a pause about {len(requests)} calls.")
    for one, request in zip(answer, requests, strict=True):
        if not one.fits([request]):
            raise TrajcheckError(f"An answer for {one.tool!r} met a question about {request.name}.")
    return list(answer)


def resume_value(payload: Any, answers: list[Answer], decisions: Sequence[Decision] | None) -> Any:
    """What to send back to the graph for one pause."""
    given = [a.sends for a in answers if not isinstance(a.sends, _Unset)]
    if given:
        if any(value is not given[0] for value in given) or len(given) != len(answers):
            raise TrajcheckError(
                "Use `sends` on a single answer: it is the reply to a whole pause."
            )
        return given[0]
    if decisions is not None and read_standard_pause(payload) is not None:
        written = [_write(d) for d in decisions]
        return written[0] if payload.get("type") == "tool_approval" else {"decisions": written}
    raise TrajcheckError(
        f"trajcheck does not know how to answer this pause: {payload!r}. "
        "Say what the graph should get back, for example approve(sends=True)."
    )


def _write(decision: Decision) -> dict[str, Any]:
    written: dict[str, Any] = {"type": decision.type}
    if decision.edited is not None:
        written["edited_action"] = decision.edited.model_dump()
    if decision.message is not None:
        written["message"] = decision.message
    return written
