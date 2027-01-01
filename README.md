# trajcheck

Tests that a LangGraph agent asked a person before it did something risky.

**It sees LangChain tools only.** A side effect in plain code inside a node is invisible to it.

```python
def test_cancel_needs_approval(trajcheck):
    run = trajcheck.record(
        graph,
        turns=["Cancel order 42"],
        answers=[approve()],
        stubs={"cancel_order": returns({"ok": True})},
    )
    run.assert_gated()
    assert run.tool_runs("cancel_order")[0].args == {"order_id": 42}
```

**Status: 0.1.1, private, early.** Not on PyPI.

## The problem

An agent can ask about a refund, and after the "yes" also cancel the order. Its messages look exactly like those of a correct run, so a test that reads messages passes.

trajcheck records what really happened: what each pause asked about, what the person said, and which tools really started. Then it fails the test:

```text
AssertionError: Gate check: failed. 2 risky tool run(s) checked.
  failed: step 12, turn 1, execute > cancel_order: cancel_order(order_id=42) ran.
  Nobody was asked about cancel_order. People were asked about: refund_order.
```

## Set up

[Install it](docs/INSTALL.md) from the git tag or from a wheel, then declare your tools once in `conftest.py`:

```python
import pytest
from trajcheck import Recorder


@pytest.fixture
def trajcheck_recorder():
    return Recorder(tools=[lookup_order, cancel_order], risky=["cancel_order"])
```

`tools` is **every** tool the agent can call. `risky` names those with a side effect. The `trajcheck` fixture is this recorder; if a test fails, it also prints the recorded run.

## What you get

**Nothing risky runs by accident.** A risky tool without a stub raises an error before its body runs, sync or async, even if the agent catches the error. So does a tool you forgot to declare.

| Stub | The tool |
|---|---|
| `returns(value)` | gives this result |
| `calls(function)` | passes its arguments to your function |
| `fails(error)` | raises this error |
| `runs_for_real()` | runs its own body. For test databases, and for tools that pause inside themselves |

**Scripted answers.** `approve()`, `reject()`, `edit({...})`, used in order, one per pause.

- Several pauses open at once: name the tool, `approve("cancel_order")`.
- One pause about several calls: a list, `[approve(), reject()]`.
- Your own pause format: say what the graph gets back, `approve(sends={"ok": True})`.

An unexpected pause or a left-over answer is an error.

**The gate check** says passed, failed or cannot tell. The [rules](docs/GATE-RULES.md) cover single use, edits, rejections, retries and parallel work.

**Everything else is a plain `assert`** on `run.events`, `run.tool_runs(name)`, `run.pauses` and `run.trajectory.final_state`.

Also: `arecord` for async graphs, `expect="paused"` or `"error"` for runs that should end that way, `max_steps`, and `config` and `context` for LangGraph. `run.save(path)` writes the run as [JSON](docs/SCHEMA.md).

## Limits

- Only LangChain tools are seen, as said at the top. Calling `tool.func(...)` of a risky tool is refused.
- A tool missing from `risky` is not checked. trajcheck cannot know that it is risky.
- What a tool does before a pause inside itself is not seen.
- `run.save` replaces keys, emails and phone numbers by pattern. **Patterns miss things**, such as names and addresses. Test output on the screen or in CI logs is not redacted at all. Use made-up data.
- One recording at a time in each process.
- LangGraph 1.1.6 to 1.3.x, Python 3.11 to 3.13. Each listed version runs in CI; the ones in between do not.

## How well does it work

On 33 hard cases, listed before the recorder was written, trajcheck was right on 33 and a [34-line script](prior_art/shared/recording.py) on 19. The [full table](docs/HARD-CASE-RESULTS.md) has both. I wrote the cases and the tool, so this shows that it handles the cases I thought of.

On [32 seeded faults](docs/SEEDED-FAULTS.md), listed before the gate check was written, it [caught 28](docs/SEEDED-FAULT-RESULTS.md). It misses a risky tool nobody marked as risky, a tool that acts before its own pause, and a side effect in plain code. For a tool that pauses inside itself, a rejection always gives "cannot tell", so a fault there is not told apart from correct behaviour.

On 21 correct agents it raised no false alarm for 19. The other two always fail the check, as forecast: the rejection just mentioned, and an agent that adds an argument the person was not shown.

A reviewer who did not write the library added [16 more agents](docs/REVIEWER-RESULTS.md). All came out as the reviewer expected.

Recording one approved call added [0.4 to 0.8 ms](docs/OVERHEAD.md) of processor time on my machine.

## Why not an existing tool

[Ten were tried](docs/PRIOR_ART.md). For repeated trials and pass rates use `agentrial`, for record and replay `agentverify`, for judges `openevals`.

## Work on it

```bash
uv sync --locked
uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest
```

MIT licence.
