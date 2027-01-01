"""Hand-written trajectories for the tests."""

from typing import Any

from trajcheck import (
    Decision,
    Event,
    Frame,
    ModelMessage,
    NodeRun,
    Pause,
    Resume,
    ToolCall,
    ToolRequest,
    ToolRun,
    Trajectory,
    Usage,
    UserMessage,
)

ORDER: dict[str, Any] = {"order_id": 42}
BOTH = (ToolRequest(name="cancel_order", args=ORDER), ToolRequest(name="refund_order", args=ORDER))


def frame(step: int, node: str, task: str | None = None) -> Frame:
    return Frame(step=step, node=node, task=task or f"{node}-{step}")


def trajectory(*events: Event, **changes: Any) -> Trajectory:
    fields: dict[str, Any] = {
        "schema_version": "trajectory.v1",
        "framework": "langgraph",
        "framework_version": "1.3.6",
        "status": "completed",
        "events": events,
    }
    return Trajectory(**fields | changes)


def approved_cancel_and_refund() -> Trajectory:
    """The example agent: look up, propose two risky calls, pause, approve, run both."""
    agent, approval, execute = frame(3, "agent"), frame(4, "approval"), frame(5, "execute")
    calls = (
        ToolCall(id="c2", name="cancel_order", args=ORDER),
        ToolCall(id="c3", name="refund_order", args=ORDER),
    )
    decisions = (Decision(type="approve"), Decision(type="approve"))
    return trajectory(
        UserMessage(seq=0, segment=0, turn=0, text="Cancel and refund order 42"),
        NodeRun(seq=1, segment=0, turn=0, path=(agent,), node="agent", outcome="ok"),
        ModelMessage(
            seq=2,
            segment=0,
            turn=0,
            path=(agent,),
            text="",
            tool_calls=calls,
            usage=Usage(input_tokens=12, output_tokens=7),
        ),
        NodeRun(seq=3, segment=0, turn=0, path=(approval,), node="approval", outcome="paused"),
        Pause(
            seq=4,
            segment=0,
            turn=0,
            path=(approval,),
            pause_id="i1",
            payload={"action_requests": [r.model_dump() for r in BOTH]},
            requests=BOTH,
        ),
        Resume(seq=5, segment=1, turn=0, pause_id="i1", value={"ok": True}, decisions=decisions),
        NodeRun(seq=6, segment=1, turn=0, path=(approval,), node="approval", outcome="ok"),
        NodeRun(seq=7, segment=1, turn=0, path=(execute,), node="execute", outcome="ok"),
        ToolRun(
            seq=8,
            segment=1,
            turn=0,
            path=(execute, frame(0, "cancel_order", "c2")),
            name="cancel_order",
            args=ORDER,
            call_id="c2",
            outcome="ok",
            result={"status": "cancelled"},
        ),
        ToolRun(
            seq=9,
            segment=1,
            turn=0,
            path=(execute, frame(0, "refund_order", "c3")),
            name="refund_order",
            args=ORDER,
            call_id="c3",
            outcome="ok",
            result=None,
        ),
        final_state={"messages": []},
    )
