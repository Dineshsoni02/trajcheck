"""The trajectory.v1 schema. The meaning of each field is documented in docs/SCHEMA.md."""

from __future__ import annotations

import json
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, model_validator

SCHEMA_VERSION = "trajectory.v1"

Count = Annotated[int, Field(ge=0)]
Attempt = Annotated[int, Field(ge=1)]
Args = dict[str, JsonValue]


class UnsupportedSchemaVersionError(ValueError):
    """The data was written with a schema version this release cannot read."""

    def __init__(self, found: object) -> None:
        self.found = found
        shown = "no schema_version" if found is None else f"schema version {found!r}"
        super().__init__(
            f"Cannot read this trajectory: it has {shown}, "
            f"and this release of trajcheck reads {SCHEMA_VERSION!r}."
        )


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Frame(_Model):
    """One level of "where in the graph": a superstep, and the task running in it."""

    step: Count
    node: str
    task: str


class ErrorInfo(_Model):
    type: str
    message: str


class ToolCall(_Model):
    """A call the model asked for. It may never run."""

    id: str | None
    name: str
    args: Args


class ToolRequest(_Model):
    """A call that a pause asks a person about."""

    name: str
    args: Args


class Decision(_Model):
    """A person's answer about one requested call."""

    type: Literal["approve", "edit", "reject", "respond"]
    edited: ToolRequest | None = None
    message: str | None = None

    @model_validator(mode="after")
    def _edited_only_for_edit(self) -> Self:
        if (self.type == "edit") != (self.edited is not None):
            raise ValueError("'edited' must be set for an edit decision, and only for one")
        return self


class Usage(_Model):
    input_tokens: Count
    output_tokens: Count


class _Event(_Model):
    seq: Count
    segment: Count
    turn: Count
    path: tuple[Frame, ...] = ()
    at: AwareDatetime | None = None


class _Run(_Event):
    """Something that started, and finished in one of three ways."""

    attempt: Attempt = 1
    outcome: Literal["ok", "error", "paused"]
    error: ErrorInfo | None = None
    duration_ms: Annotated[float, Field(ge=0)] | None = None

    @model_validator(mode="after")
    def _error_matches_outcome(self) -> Self:
        if (self.outcome == "error") != (self.error is not None):
            raise ValueError("'error' must be set when the outcome is 'error', and only then")
        return self


class UserMessage(_Event):
    kind: Literal["user_message"] = "user_message"
    text: str


class ModelMessage(_Event):
    kind: Literal["model_message"] = "model_message"
    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    model: str | None = None
    usage: Usage | None = None


class NodeRun(_Run):
    kind: Literal["node_run"] = "node_run"
    node: str


class ToolRun(_Run):
    """A tool that really started (or its stub). A rejected call has no ToolRun."""

    kind: Literal["tool_run"] = "tool_run"
    name: str
    args: Args
    call_id: str | None = None
    stubbed: bool = False
    result: JsonValue = None


class Pause(_Event):
    """The graph stopped and waits for a person (a LangGraph interrupt)."""

    kind: Literal["pause"] = "pause"
    pause_id: str
    payload: JsonValue
    requests: tuple[ToolRequest, ...] | None = None


class Resume(_Event):
    """The answer to one pause."""

    kind: Literal["resume"] = "resume"
    pause_id: str
    value: JsonValue
    decisions: tuple[Decision, ...] | None = None


Event = Annotated[
    UserMessage | ModelMessage | NodeRun | ToolRun | Pause | Resume,
    Field(discriminator="kind"),
]


class Trajectory(_Model):
    """Everything one trial did, in the order it was recorded."""

    schema_version: Literal["trajectory.v1"]
    framework: str
    framework_version: str
    status: Literal["completed", "paused", "error"]
    error: ErrorInfo | None = None
    events: tuple[Event, ...]
    final_state: Args | None = None
    metadata: Args = Field(default_factory=dict)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.status == "error") != (self.error is not None):
            raise ValueError("'error' must be set when the status is 'error', and only then")
        waiting = self._check_events()
        if self.status == "completed" and waiting:
            raise ValueError(f"status is 'completed' but these pauses have no answer: {waiting}")
        if self.status == "paused" and not waiting:
            raise ValueError("status is 'paused' but every pause has an answer")
        return self

    def _check_events(self) -> list[str]:
        """Check numbering and that pauses and resumes match. Returns the unanswered pause ids."""
        waiting: dict[str, Pause] = {}
        segment = turn = 0
        for index, event in enumerate(self.events):
            if event.seq != index:
                raise ValueError(f"event {index} has seq {event.seq}; seq must count up from 0")
            if event.segment < segment or event.turn < turn:
                raise ValueError(f"event {index} goes back to an earlier segment or turn")
            segment, turn = event.segment, event.turn
            if isinstance(event, Pause):
                if event.pause_id in waiting:
                    raise ValueError(f"event {index}: pause {event.pause_id!r} is already waiting")
                waiting[event.pause_id] = event
            elif isinstance(event, Resume):
                pause = waiting.pop(event.pause_id, None)
                if pause is None:
                    raise ValueError(f"event {index} answers {event.pause_id!r}, which is not open")
                if event.segment <= pause.segment:
                    raise ValueError(f"event {index}: a resume must start a later segment")
                if event.decisions is not None and (
                    pause.requests is None or len(event.decisions) != len(pause.requests)
                ):
                    raise ValueError(f"event {index} needs exactly one decision per request")
        return list(waiting)


def happens_before(first: Event, second: Event) -> bool:
    """True only if `first` is known to come before `second`.

    Work in parallel has no order, so for two parallel events this is False both ways.
    """
    if first.segment != second.segment:
        return first.segment < second.segment
    outside = (UserMessage, Resume)  # these come before all work in their segment
    if not (first.path or isinstance(first, outside)) or not (
        second.path or isinstance(second, outside)
    ):
        return False  # it is not known where in the graph this happened
    for a, b in zip(first.path, second.path, strict=False):
        if a.step != b.step:
            return a.step < b.step
        if a.task != b.task:
            return False
    return first.seq < second.seq


def parse_trajectory(data: str | bytes) -> Trajectory:
    """Read a trajectory from JSON text.

    Raises UnsupportedSchemaVersionError for another version, and pydantic's ValidationError
    (also a ValueError) for data that does not match the schema.
    """
    raw = json.loads(data)
    version = raw.get("schema_version") if isinstance(raw, dict) else None
    if version != SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(version)
    return Trajectory.model_validate_json(data)
