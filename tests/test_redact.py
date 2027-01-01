import json
import re
from pathlib import Path
from typing import Any

import pytest
from hard_cases import line, plan
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from langgraph.prebuilt import ToolNode
from trajectories import approved_cancel_and_refund, trajectory

from trajcheck import DEFAULT_PATTERNS, Recorder, UserMessage, parse_trajectory, redact

# Put together here so that secret scanners do not report this file.
API_KEY = "sk-" + "test" * 6
GITHUB = "ghp_" + "a1B2" * 9
JWT = ".".join(["eyJ" + "hbGci" * 3, "eyJ" + "zdWIi" * 3, "c2ln" * 4])


def clean(text: str) -> str:
    done = redact(trajectory(UserMessage(seq=0, segment=0, turn=0, text=text)))
    event = done.events[0]
    assert isinstance(event, UserMessage)
    return event.text


def test_T_RED_01_checks_see_the_original_and_the_file_does_not(tmp_path: Path) -> None:
    @tool
    def call_back(phone: str, email: str, api_key: str) -> str:
        """Ask for a call."""
        return f"will call {phone}"

    args = {"phone": "+91 98765 43210", "email": "asha@example.com", "api_key": API_KEY}
    graph = line(("plan", plan(("call_back", args))), ("tools", ToolNode([call_back])))
    message = f"I am asha@example.com, 9876543210, key {API_KEY}"
    run = Recorder([call_back], []).record(graph, [message])

    assert run.tool_runs("call_back")[0].args == args
    run.save(tmp_path / "run.json")
    text = (tmp_path / "run.json").read_text(encoding="utf-8")
    for secret in ("98765", "asha", API_KEY):
        assert secret not in text
    saved = parse_trajectory(text)
    assert len(saved.events) == len(run.events)
    assert [e.path for e in saved.events] == [e.path for e in run.events]
    assert run.tool_runs("call_back")[0].args == args  # the run in memory is unchanged


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (f"key {API_KEY}.", "key [key]."),
        (GITHUB, "[key]"),
        ("AKIA" + "ABCD" * 4, "[key]"),
        (JWT, "[key]"),
        ("Authorization: Bearer abcdef0123456789", "Authorization: [key]"),
        ("password=hunter22 ok", "[key] ok"),
        ("-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----", "[private key]"),
        ("write to a.b+c@mail.example.co.in now", "write to [email] now"),
        ("call +91-98765-43210", "call [phone]"),
        ("call (022) 2345 6789 1", "call [phone]"),
        ("call 09876543210", "call [phone]"),
    ],
)
def test_T_RED_01_what_is_found(text: str, expected: str) -> None:
    assert clean(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Order 42 costs 499.00 rupees",
        "2027-01-01 12:30:00",
        "2027-01-01T12:30:00.123456+05:30",
        "01a2d186-13b3-7bba-af00-8ebc42d17155",
        "the token was refreshed",
        "user@host",
    ],
)
def test_what_is_left_alone(text: str) -> None:
    assert clean(text) == text


def test_numbers_field_names_and_nested_values() -> None:
    state: dict[str, Any] = {
        "phone": 9876543210,
        "price": 49900,
        "ok": True,
        "Api-Key": "short",
        "token": None,
        "a@example.com": 1,
        "b@example.com": 2,
        "deep": [{"password": "x"}],
    }
    assert redact(trajectory(final_state=state)).final_state == {
        "phone": "[phone]",
        "price": 49900,
        "ok": True,
        "Api-Key": "[secret]",
        "token": None,
        "[email]": 1,
        "[email]'": 2,
        "deep": [{"password": "[secret]"}],
    }


def test_nothing_to_hide_means_no_change() -> None:
    original = approved_cancel_and_refund()
    assert redact(original) == original


def test_own_patterns(tmp_path: Path) -> None:
    graph = line(("n", lambda state: {}))
    run = Recorder([], []).record(
        graph, [{"messages": [HumanMessage("flat B-1204")], "answers": {}}]
    )
    run.save(tmp_path / "a.json", {**DEFAULT_PATTERNS, "flat": r"\bB-\d{4}\b"})
    text = (tmp_path / "a.json").read_text(encoding="utf-8")
    assert "B-1204" not in text
    assert "[flat]" in text
    with pytest.raises(re.error):
        run.save(tmp_path / "b.json", {"bad": "("})
    assert not (tmp_path / "b.json").exists()
    assert json.loads(text)["schema_version"] == "trajectory.v1"
