import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from trajectories import BOTH, ORDER, approved_cancel_and_refund, frame, trajectory

from trajcheck import (
    Decision,
    ErrorInfo,
    Event,
    NodeRun,
    Pause,
    Resume,
    ToolRequest,
    ToolRun,
    Trajectory,
    UnsupportedSchemaVersionError,
    UserMessage,
    happens_before,
    parse_trajectory,
)

SCHEMA_FILE = Path(__file__).parents[1] / "docs" / "trajectory.v1.schema.json"


def tool(seq: int, segment: int, *path: Any, name: str = "t") -> ToolRun:
    return ToolRun(seq=seq, segment=segment, turn=0, path=path, name=name, args=ORDER, outcome="ok")


def pause(seq: int, segment: int = 0, **changes: Any) -> Pause:
    fields: dict[str, Any] = {"pause_id": "i1", "payload": "ok?"}
    return Pause(seq=seq, segment=segment, turn=0, **fields | changes)


def resume(seq: int, segment: int = 1, **changes: Any) -> Resume:
    fields: dict[str, Any] = {"pause_id": "i1", "value": True}
    return Resume(seq=seq, segment=segment, turn=0, **fields | changes)


# --- saving and loading ---


def test_T_REC_10_save_and_load_gives_an_identical_trajectory(tmp_path: Path) -> None:
    original = approved_cancel_and_refund()
    file = tmp_path / "trajectory.json"
    file.write_text(original.model_dump_json(), encoding="utf-8")
    loaded = parse_trajectory(file.read_bytes())
    assert loaded == original
    assert loaded.model_dump_json() == original.model_dump_json()


def test_T_REC_10_awkward_values_survive() -> None:
    event = ToolRun(
        seq=0,
        segment=0,
        turn=0,
        at=datetime(2027, 1, 1, 12, 30, 0, 123456, tzinfo=UTC),
        duration_ms=0.1,
        name="t",
        args={"text": 'पनीर "</script>"\n', "big": 2**70, "none": None, "deep": [{"a": [1.5]}]},
        outcome="ok",
        result=[],
    )
    original = trajectory(event)
    assert parse_trajectory(original.model_dump_json()) == original


@pytest.mark.parametrize("found", ["trajectory.v2", 1, None])
def test_T_REC_11_unknown_version_names_both_versions(found: object) -> None:
    data = json.loads(approved_cancel_and_refund().model_dump_json())
    data["schema_version"] = found
    data["a_field_from_the_future"] = True
    with pytest.raises(UnsupportedSchemaVersionError) as caught:
        parse_trajectory(json.dumps(data))
    assert "'trajectory.v1'" in str(caught.value)
    assert ("no schema_version" if found is None else repr(found)) in str(caught.value)


def test_T_REC_11_missing_version_and_wrong_shape() -> None:
    for text in ("{}", "[]", "3"):
        with pytest.raises(UnsupportedSchemaVersionError, match="no schema_version"):
            parse_trajectory(text)


def test_text_that_is_not_json_is_a_value_error() -> None:
    with pytest.raises(ValueError, match="Expecting value"):
        parse_trajectory("not json")


def test_published_json_schema_matches_the_models() -> None:
    """Regenerate with: uv run python tests/write_json_schema.py"""
    published = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    assert published == Trajectory.model_json_schema()


# --- strictness ---


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), {1, 2}, b"x", object()])
def test_values_that_json_cannot_hold_are_refused(bad: object) -> None:
    with pytest.raises(ValidationError):
        ToolRun.model_validate(
            {"seq": 0, "segment": 0, "turn": 0, "name": "t", "args": {"a": bad}, "outcome": "ok"}
        )


def test_unknown_fields_are_refused() -> None:
    with pytest.raises(ValidationError, match="extra_forbidden"):
        UserMessage.model_validate({"seq": 0, "segment": 0, "turn": 0, "text": "", "extra": 1})


def test_time_without_a_zone_is_refused() -> None:
    with pytest.raises(ValidationError, match="timezone_aware"):
        UserMessage(seq=0, segment=0, turn=0, text="", at=datetime(2027, 1, 1))


def test_error_details_and_outcome_must_agree() -> None:
    base: dict[str, Any] = {"seq": 0, "segment": 0, "turn": 0, "node": "n"}
    failure = ErrorInfo(type="ValueError", message="boom")
    NodeRun(**base, outcome="error", error=failure)
    for outcome, error in (("ok", failure), ("paused", failure), ("error", None)):
        with pytest.raises(ValidationError, match="'error' must be set"):
            NodeRun.model_validate(base | {"outcome": outcome, "error": error})


def test_edited_arguments_only_with_an_edit_decision() -> None:
    edited = ToolRequest(name="cancel_order", args={"order_id": 43})
    assert Decision(type="edit", edited=edited).edited == edited
    for kind, value in (("edit", None), ("approve", edited)):
        with pytest.raises(ValidationError, match="'edited' must be set"):
            Decision.model_validate({"type": kind, "edited": value})


# --- consistency of a whole trajectory ---


def _invalid(message: str, *events: Event, **changes: Any) -> None:
    with pytest.raises(ValidationError, match=message):
        trajectory(*events, **changes)


def test_numbering_must_be_gapless_and_never_go_back() -> None:
    _invalid("seq must count up", tool(1, 0))
    _invalid("seq must count up", tool(0, 0), tool(0, 0))
    _invalid("earlier segment or turn", tool(0, 1), tool(1, 0))


def test_a_resume_needs_an_open_pause_and_a_later_segment() -> None:
    _invalid("is not open", resume(0))
    _invalid("is not open", pause(0), resume(1), resume(2, 2))
    _invalid("later segment", pause(0), resume(1, 0))


def test_the_same_open_pause_cannot_be_recorded_twice() -> None:
    """LangGraph reports a subgraph's pause at both levels; the recorder must keep one."""
    _invalid("already waiting", pause(0), pause(1), status="paused")


def test_a_pause_id_can_be_used_again_after_its_answer() -> None:
    """A node that asks again after an invalid answer raises the same id."""
    trajectory(pause(0), resume(1), pause(2, 1), resume(3, 2))


def test_decisions_must_match_the_requests() -> None:
    approve = Decision(type="approve")
    trajectory(pause(0, requests=BOTH), resume(1, decisions=(approve, approve)))
    _invalid("one decision per request", pause(0, requests=BOTH), resume(1, decisions=(approve,)))
    _invalid("one decision per request", pause(0), resume(1, decisions=(approve,)))


def test_a_run_that_still_waits_is_never_called_completed() -> None:
    _invalid("no answer", pause(0), status="completed")
    _invalid("every pause has an answer", tool(0, 0), status="paused")
    assert trajectory(pause(0), status="paused").status == "paused"


def test_status_error_needs_details() -> None:
    _invalid("'error' must be set", status="error")
    _invalid("'error' must be set", error=ErrorInfo(type="E", message=""))


# --- order ---


def test_order_across_a_pause() -> None:
    events = approved_cancel_and_refund().events
    asked, answered, cancel, refund = events[4], events[5], events[8], events[9]
    assert happens_before(asked, answered)
    assert happens_before(answered, cancel)
    assert happens_before(asked, refund)
    assert not happens_before(cancel, asked)


def test_calls_from_one_message_have_no_order() -> None:
    cancel, refund = approved_cancel_and_refund().events[8:10]
    assert not happens_before(cancel, refund)
    assert not happens_before(refund, cancel)


def test_parallel_nodes_have_no_order_but_steps_do() -> None:
    left = tool(0, 0, frame(1, "left"))
    right = tool(1, 0, frame(1, "right"))
    later = tool(2, 0, frame(2, "join"))
    assert not happens_before(left, right)
    assert not happens_before(right, left)
    assert happens_before(left, later)
    assert happens_before(right, later)


def test_order_inside_a_subgraph() -> None:
    sub, other = frame(1, "sub"), frame(1, "other")
    first = tool(0, 0, sub, frame(1, "x"))
    second = tool(1, 0, sub, frame(2, "y"))
    beside = tool(2, 0, other, frame(5, "z"))
    after = tool(3, 0, frame(2, "end"))
    assert happens_before(first, second)
    assert not happens_before(first, beside)
    assert not happens_before(beside, second)
    assert happens_before(second, after)


def test_a_sibling_running_while_a_branch_pauses_is_not_after_the_pause() -> None:
    """Otherwise an ungated tool beside the approval node would look approved."""
    asked = pause(0, path=(frame(1, "approval"),))
    sibling = tool(1, 0, frame(1, "execute"))
    assert not happens_before(asked, sibling)


def test_an_event_never_comes_before_itself() -> None:
    for event in approved_cancel_and_refund().events:
        assert not happens_before(event, event)


def test_work_at_an_unknown_place_has_no_order_within_its_segment() -> None:
    known, unknown = tool(0, 1, frame(1, "a")), tool(1, 1)
    assert not happens_before(known, unknown)
    assert not happens_before(unknown, known)
    assert happens_before(tool(0, 0), tool(1, 1))
    assert happens_before(resume(0), unknown)
    assert not happens_before(unknown, resume(0))
