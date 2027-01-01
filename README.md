# trajcheck

Checks, in ordinary pytest, that a LangGraph agent asked a person before it did something risky.

**Status: milestone 0. There is nothing to use yet.** This repo holds a comparison of existing tools, a draft format for recording agent runs, and an example agent. What gets built next depends on a scope decision: see [docs/PRIOR_ART.md](docs/PRIOR_ART.md).

## The problem

An agent can pause to ask about a refund, then run a refund **and** a cancellation. Its messages look the same as those of a correct run, so a test that reads messages passes. To catch the fault, a test needs to know what each pause asked about, what the person answered, and which tools really started.

## What is here

| Path | Content |
|---|---|
| `docs/PRIOR_ART.md` | Ten tools tested on the same agent, and a recommendation |
| `docs/SCHEMA.md` | The `trajectory.v1` format |
| `src/trajcheck/` | The format as typed, validated models |
| `examples/shop_agent/` | A small agent with one correct and three faulty versions |
| `prior_art/` | The experiments and their saved output |
| `docs/reports/M0.md` | What was done and measured |

## Run the checks

Needs [uv](https://docs.astral.sh/uv/). No API key or account.

```bash
uv sync --locked
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest
```

Run one comparison experiment: `prior_art/run.sh agentverify`

## Licence

MIT
