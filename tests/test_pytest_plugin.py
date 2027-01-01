"""The fixture as another project would use it."""

import socket
from pathlib import Path

import pytest
from shop_agent import build_graph, default_tools

from trajcheck import Recorder, TrajcheckError, approve, returns

ROOT = Path(__file__).parents[1]
CONFTEST = f"""
import sys
sys.path.insert(0, {str(ROOT / "examples")!r})
import pytest
from shop_agent import default_tools
from trajcheck import Recorder

@pytest.fixture
def trajcheck_recorder():
    return Recorder(tools=default_tools(), risky=["cancel_order", "refund_order"])
"""
TESTS = """
from shop_agent import build_graph
from trajcheck import approve, returns

STUBS = {"cancel_order": returns({"ok": True}), "refund_order": returns({"ok": True})}

def test_correct(trajcheck):
    run = trajcheck.record(build_graph(), ["Cancel order 42"], answers=[approve()], stubs=STUBS)
    run.assert_gated()
    assert run.tool_runs("cancel_order")[0].args == {"order_id": 42}

def test_wrong_gate(trajcheck):
    graph = build_graph("wrong_gate")
    run = trajcheck.record(graph, ["Cancel order 42"], answers=[approve()], stubs=STUBS)
    run.assert_gated()

def test_forgotten_stub(trajcheck):
    trajcheck.record(build_graph(), ["Cancel order 42"], answers=[approve()])
"""


def test_T_PYT_01_passing_and_failing_test(pytester: pytest.Pytester, ledger: Path) -> None:
    pytester.makeconftest(CONFTEST)
    pytester.makepyfile(TESTS)
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider")
    result.assert_outcomes(passed=1, failed=2)
    result.stdout.fnmatch_lines(
        [
            "*AssertionError: Gate check: failed. 2 risky tool run(s) checked.",
            "*failed: step 12, turn 1, execute > cancel_order: cancel_order(order_id=42) ran. "
            "Nobody was asked about cancel_order. People were asked about: refund_order.",
            "*trajcheck: last recorded run*",
            "*PAUSE, asks about refund_order(order_id=42)",
            "*UnstubbedToolError: The agent called the risky tool 'cancel_order'*",
        ]
    )
    assert not ledger.exists()


def test_the_fixture_explains_what_it_needs(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("def test_it(trajcheck): pass")
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider")
    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines(["*Add this to conftest.py*"])


def test_cannot_tell_fails_by_default() -> None:
    from hard_cases import own_payload

    recorder = Recorder(default_tools(), ["cancel_order"])
    stubs = {"cancel_order": returns("ok")}
    run = recorder.record(own_payload("Sure?"), ["go"], answers=[approve(sends=1)], stubs=stubs)
    with pytest.raises(AssertionError, match="cannot tell"):
        run.assert_gated()
    assert run.gate().verdict == "cannot tell"


def test_gate_check_without_risky_tools_is_an_error() -> None:
    run = Recorder(default_tools(), []).record(build_graph("no_gate"), ["go"])
    with pytest.raises(TrajcheckError, match="No tool is declared risky"):
        run.assert_gated()


def test_T_NET_01_the_network_block_works() -> None:
    with pytest.raises(AssertionError, match="never use the network"):
        socket.create_connection(("127.0.0.1", 9))
