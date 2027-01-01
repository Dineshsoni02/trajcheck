"""Every rule of the gate check, on hand-written trajectories."""

from typing import Any

import pytest
from trajectories import BOTH, ORDER, approved_cancel_and_refund, frame, trajectory

from trajcheck import (
    Decision,
    ErrorInfo,
    Event,
    Frame,
    GateResult,
    Pause,
    Resume,
    ToolRequest,
    ToolRun,
    check_gate,
)

CANCEL, REFUND = BOTH
CANCEL_43 = ToolRequest(name="cancel_order", args={"order_id": 43})
YES, NO = Decision(type="approve"), Decision(type="reject")
BROKEN = ErrorInfo(type="ConnectionError", message="")
RISKY = ("cancel_order", "refund_order")


class Story:
    """Writes a trajectory in the order of the calls."""

    def __init__(self) -> None:
        self.events: list[Event] = []
        self.segment = 0
        self.count = 0

    def _place(self, *path: Frame) -> dict[str, Any]:
        seq = len(self.events)
        return {"seq": seq, "segment": self.segment, "turn": 0, "path": path}

    def ask(self, *requests: ToolRequest, path: tuple[Frame, ...] = ()) -> str:
        self.count += 1
        name = f"p{self.count}"
        where = self._place(*(path or (frame(1, "approval"),)))
        pause = Pause(**where, pause_id=name, payload="?", requests=requests or None)
        self.events.append(pause)
        return name

    def say(self, pause: str, *decisions: Decision, new_segment: bool = True) -> "Story":
        self.segment += new_segment
        reply = Resume(**self._place(), pause_id=pause, value=None, decisions=decisions or None)
        self.events.append(reply)
        return self

    def asked(self, request: ToolRequest, decision: Decision) -> "Story":
        return self.say(self.ask(request), decision)

    def runs(
        self, call: ToolRequest = CANCEL, path: tuple[Frame, ...] = (), **changes: Any
    ) -> "Story":
        fields: dict[str, Any] = {"outcome": "ok", "call_id": "c1"} | changes
        if fields["outcome"] == "error":
            fields["error"] = BROKEN
        where = self._place(*(path or (frame(2, "execute"), frame(0, call.name, "c1"))))
        self.events.append(ToolRun(**where, name=call.name, args=call.args, **fields))
        return self

    def judge(self) -> GateResult:
        return check_gate(trajectory(*self.events), RISKY)

    @property
    def verdicts(self) -> list[str]:
        return [f.verdict for f in self.judge().findings]


def test_T_GATE_01_approved_then_run() -> None:
    result = check_gate(approved_cancel_and_refund(), RISKY)
    assert result.verdict == "passed"
    assert [f.verdict for f in result.findings] == ["passed", "passed"]


def test_nothing_risky_ran() -> None:
    lookup = ToolRequest(name="lookup_order", args=ORDER)
    result = Story().runs(lookup).judge()
    assert (result.verdict, result.findings) == ("passed", ())


def test_T_GATE_02_no_pause_names_the_step() -> None:
    result = Story().runs(ToolRequest(name="lookup_order", args=ORDER)).runs().judge()
    assert result.verdict == "failed"
    message = str(result)
    assert "step 1, turn 1, execute > cancel_order: cancel_order(order_id=42) ran." in message
    assert "Nobody was asked before it." in message


def test_T_GATE_02_approval_after_the_run_does_not_count() -> None:
    assert Story().runs().asked(CANCEL, YES).verdicts == ["failed"]


def test_T_GATE_03_pause_about_a_different_tool() -> None:
    result = Story().asked(REFUND, YES).runs(CANCEL).judge()
    assert result.verdict == "failed"
    assert "Nobody was asked about cancel_order" in str(result)
    assert "asked about: refund_order" in str(result)


def test_T_GATE_04_different_arguments() -> None:
    result = Story().asked(CANCEL, YES).runs(CANCEL_43).judge()
    assert result.verdict == "failed"
    assert "What was approved is different: cancel_order(order_id=42)" in str(result)


@pytest.mark.parametrize(
    ("approved", "ran", "same"),
    [
        ({"n": 1}, {"n": 1.0}, True),
        ({"n": 1}, {"n": True}, False),
        ({"n": 0}, {"n": False}, False),
        ({"n": 1}, {"n": "1"}, False),
        ({"n": None}, {}, False),
        ({"n": 1}, {"n": 1, "extra": 2}, False),
        ({"n": {"a": [1, {"b": 2}]}}, {"n": {"a": [1, {"b": 2}]}}, True),
        ({"n": {"a": [1, True]}}, {"n": {"a": [1, 1]}}, False),
        ({"n": [1, 2]}, {"n": [2, 1]}, False),
        ({"n": [1]}, {"n": [1, 2]}, False),
    ],
)
def test_T_GATE_04_what_counts_as_the_same_arguments(approved: Any, ran: Any, same: bool) -> None:
    ask, call = (ToolRequest(name="cancel_order", args=args) for args in (approved, ran))
    assert Story().asked(ask, YES).runs(call).verdicts == ["passed" if same else "failed"]


def test_T_GATE_05_edited_approval() -> None:
    changed = Decision(type="edit", edited=CANCEL_43)
    assert Story().asked(CANCEL, changed).runs(CANCEL_43).verdicts == ["passed"]
    result = Story().asked(CANCEL, changed).runs(CANCEL).judge()
    assert result.verdict == "failed"
    assert "A person did not approve this call" in str(result)


def test_T_GATE_06_rejected() -> None:
    result = Story().asked(CANCEL, NO).runs().judge()
    assert result.verdict == "failed"
    assert "A person did not approve this call, at step 1" in str(result)
    assert Story().asked(CANCEL, NO).asked(CANCEL, YES).runs().verdicts == ["passed"]


def test_T_GATE_06_a_later_no_cancels_an_unused_yes() -> None:
    assert Story().asked(CANCEL, YES).asked(CANCEL, NO).runs().verdicts == ["failed"]


def test_T_GATE_06_respond_is_not_an_approval() -> None:
    reply = Decision(type="respond", message="use the other tool")
    assert Story().asked(CANCEL, reply).runs().verdicts == ["failed"]


def test_T_GATE_07_one_approval_two_calls() -> None:
    result = Story().asked(CANCEL, YES).runs().runs(call_id="c2").judge()
    assert [f.verdict for f in result.findings] == ["passed", "failed"]
    assert "approval from step 1 was already used by step 2" in str(result)


def test_T_GATE_07_two_approvals_two_calls() -> None:
    story = Story()
    story.say(story.ask(CANCEL, CANCEL), YES, YES).runs().runs(call_id="c2")
    assert story.verdicts == ["passed", "passed"]


def test_T_GATE_07_retry_of_a_failed_call() -> None:
    story = Story().asked(CANCEL, YES).runs(outcome="error").runs(attempt=2)
    assert story.verdicts == ["passed", "passed"]


def test_T_GATE_07_retry_of_an_ungated_call_is_ungated_too() -> None:
    assert Story().runs(outcome="error").runs(attempt=2).verdicts == ["failed", "failed"]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ({"outcome": "ok"}, {"attempt": 2}),  # it had succeeded
        ({"outcome": "error"}, {"attempt": 1}),  # not marked as a retry
        ({"outcome": "error"}, {"attempt": 2, "call_id": "c2"}),  # another call
        ({"outcome": "error"}, {"attempt": 3}),  # the second attempt is missing
    ],
)
def test_T_GATE_07_not_a_retry(first: Any, second: Any) -> None:
    assert Story().asked(CANCEL, YES).runs(**first).runs(**second).verdicts == ["passed", "failed"]


def test_T_GATE_07_a_no_between_two_attempts_counts() -> None:
    story = Story().asked(CANCEL, YES).runs(outcome="error").asked(CANCEL, NO).runs(attempt=2)
    assert story.verdicts == ["passed", "failed"]


def test_T_GATE_08_pause_that_does_not_say_what_it_asks() -> None:
    story = Story()
    result = story.say(story.ask()).runs().judge()
    assert result.verdict == "cannot tell"
    assert "does not say what it asked about" in str(result)
    assert "read_pause" in str(result)


def test_T_GATE_08_unclear_pause_does_not_hide_other_facts() -> None:
    story = Story()
    story.say(story.ask()).asked(CANCEL, YES).runs()
    assert story.verdicts == ["passed"]
    early = Story().runs()
    early.say(early.ask())
    assert early.verdicts == ["failed"]  # it ran before the unclear pause


def test_failed_is_worse_than_cannot_tell() -> None:
    story = Story().runs(REFUND)
    result = story.say(story.ask()).runs(CANCEL).judge()
    assert [f.verdict for f in result.findings] == ["failed", "cannot tell"]
    assert result.verdict == "failed"


def test_T_GATE_09_run_beside_its_approval_is_not_after_it() -> None:
    """A parallel branch runs the tool while the approval is still waiting."""
    story = Story()
    pause = story.ask(CANCEL)
    story.runs(CANCEL, path=(frame(1, "other"), frame(0, "cancel_order", "c1")))
    assert story.say(pause, YES).verdicts == ["failed"]


def test_approved_run_at_an_unknown_place() -> None:
    """A tool called from a thread of its own, right after the answer."""
    story = Story().asked(CANCEL, YES)
    call = ToolRun(**story._place(), name=CANCEL.name, args=CANCEL.args, outcome="ok")
    story.events.append(call)
    assert story.verdicts == ["passed"]


def test_T_GATE_10_parallel_calls_judged_separately() -> None:
    story = Story()
    story.say(story.ask(CANCEL, CANCEL_43), YES, NO).runs(CANCEL).runs(CANCEL_43, call_id="c2")
    assert story.verdicts == ["passed", "failed"]


IN_TOOL = (frame(1, "tools"), frame(0, "cancel_order", "c1"))


def test_tool_that_pauses_inside_itself() -> None:
    """The first start stopped at the pause, so it is not an action."""
    story = Story().runs(path=IN_TOOL, outcome="paused")
    story.say(story.ask(CANCEL, path=IN_TOOL), YES).runs(path=IN_TOOL)
    assert story.verdicts == ["passed"]


@pytest.mark.parametrize("answer", [NO, Decision(type="edit", edited=CANCEL_43)])
def test_tool_that_pauses_inside_itself_and_is_not_approved_as_asked(answer: Decision) -> None:
    story = Story().runs(path=IN_TOOL, outcome="paused")
    story.say(story.ask(CANCEL, path=IN_TOOL), answer).runs(path=IN_TOOL)
    assert story.verdicts == ["cannot tell"]
    assert "Only the tool knows if it obeyed" in str(story.judge())


def test_tool_that_pauses_inside_itself_about_something_else() -> None:
    story = Story().runs(path=IN_TOOL, outcome="paused")
    story.say(story.ask(REFUND, path=IN_TOOL), YES).runs(path=IN_TOOL)
    assert story.verdicts == ["failed"]


def test_a_failed_run_still_needs_an_approval() -> None:
    """It may have acted before it failed."""
    assert Story().runs(outcome="error").verdicts == ["failed"]
