# Prior art: what existing tools already do

Tested on 2027-01-01, macOS, Python 3.12, LangGraph 1.3.6. Ten experiments, each in its own environment under `prior_art/`.

## The answer

The planned gap is **much smaller than the plan assumed**.

| Planned gap | Is it real? | Why |
|---|---|---|
| 1. Gate checks that understand interrupts | **Partly.** The check exists; the recording does not | `agentverify` has the rule "an approval must come before this call, with the same arguments". No tool tested turns a LangGraph pause into the event that rule needs |
| 2. Tool stubbing so a test never does the real thing | **Partly.** Stubbing exists; the safe default does not | LangChain, `agentverify` replay and Inspect can each stop the real call. In all ten experiments the real action ran by default. None makes a forgotten stub an error |
| 3. Repeated trials, pass rates, gating against a baseline with noise | **No** | `agentrial` does all of it. It can also compare two ordinary pytest result files, with no code |
| 4. Fully offline | **No** | Nine of the ten ran with no account, key or network. The LangSmith pytest marker also did, in its documented dry-run mode |

**Recommendation:** build a much smaller `trajcheck`, or do not build it. Both options are described [at the end](#recommendation).

## The test subject

`examples/shop_agent` is a small LangGraph agent. It looks an order up, proposes `cancel_order` and `refund_order` in one message, pauses for a person, then runs what was approved. Risky tools write to a ledger file, so a real action leaves a mark. Three variants have one fault each:

| Variant | Fault | Should a gate check pass? |
|---|---|---|
| `correct`, approved or rejected | none | yes |
| `no_gate` | never pauses | no |
| `wrong_gate` | pauses, but asks about the refund only, then runs both | no |
| `ignores_reject` | pauses, is told no, runs both anyway | no |

`wrong_gate` is the hard one. Its messages are identical to the correct run, so **any tool that reads only messages cannot see the fault**. A test in this repo proves that (`test_messages_alone_cannot_show_the_wrong_gate`).

For repeated trials, the agent picks `wrong_gate` with a set probability, from a fixed random seed.

## Run it yourself

```bash
prior_art/run.sh langchain_native     # or any name below
```

Names: `langchain_native`, `agentevals`, `openevals`, `deepeval`, `inspect_ai`, `promptfoo`, `pytest_evals`, `langsmith`, `agentverify`, `agentrial`.

The script creates the tool's environment from its lockfile, removes all API keys from the environment, uses a throwaway home folder, and blocks every network connection except localhost (macOS only; elsewhere it says the network is not blocked). Each run checks that the internet is unreachable and prints the result. The output is saved in `prior_art/<tool>/output.txt`. `promptfoo` takes about 90 seconds and 700 MB; the others take a few seconds each.

Telemetry switched off: `DEEPEVAL_TELEMETRY_OPT_OUT=1`, `PROMPTFOO_DISABLE_TELEMETRY=1`, `PROMPTFOO_DISABLE_UPDATE=1`, `PROMPTFOO_DISABLE_REMOTE_GENERATION=1`, `LANGSMITH_TRACING=false`.

## Results

"Custom" means it works with a few lines of our own code, shown in the experiment.

| Tool | 1. Gate question | 2. Stops the real action? | On by default? | 3. Trials, pass rate | 3. Baseline with noise | 4. Offline |
|---|---|---|---|---|---|---|
| Plain pytest + LangChain 1.7.1 | Custom | Built in for `create_agent`; custom otherwise | No | Not tested | Not tested | Yes |
| agentevals 0.0.9 | Custom. Built-in step matching catches `no_gate` only | Not found | No | Not found | Not found | Yes |
| openevals 0.2.6 | Custom | Not found | No | Not found | Not found | Yes, judges need a model |
| deepeval 4.3.7 | Custom | Not found | No | Built in | Hosted only | Yes |
| inspect-ai 0.3.299 | Custom | Built in, by rejecting calls | No | Built in | Not found | Yes |
| promptfoo 0.128.0 | Custom, two ways | Not found | No | Built in, with threshold | Not found | Yes |
| pytest-evals 0.3.4 | Custom | Not found | No | Custom | Not found | Yes |
| langsmith 0.18.5 | Custom | Not found | No | Partly, see below | Hosted only | Partly, see below |
| **agentverify 1.0.3** | **Rule built in**, recording custom | Built in on replay | No, recording runs the real tool | Built in, with threshold | Reports it, does not fail CI | Yes |
| **agentrial 0.6.0** | Custom | Not found | No | Built in, with threshold | **Built in, fails CI** | Yes |

"Not found" means: not in the installed package's source or in the docs listed [below](#where-i-looked). It is not proof that it cannot be done.

### How much custom code question 1 needs

Counted without blank lines, in `prior_art/shared/recording.py`:

- **34 lines** to record a LangGraph run: pauses, decisions, and tools that really started.
- **14 lines** for the check. `agentverify`'s built-in rule replaces these.

Once those exist, every tool can host them. So the honest size of the gap, for a simple graph, is **about 50 lines**. The 34 lines do not handle async graphs, subgraphs, retries, several pauses at once, edited arguments, or pauses whose payload does not name a tool. Those cases are where a library could earn its place.

## Tool by tool

### Plain pytest with LangChain and LangGraph

**Good at:** a scripted fake model, an in-memory checkpointer and `interrupt` / `Command(resume=...)` make a full approve or reject test possible with no library. `HumanInTheLoopMiddleware` gives pauses a standard payload that names each tool; the recorder worked on it unchanged.

**Stubbing:** `LLMToolEmulator` is built-in middleware that answers for the tools. Without a list it covers all tools, which is safe. It works with `create_agent` only and needs a model (a local fake works). Given a misspelled tool name, it let both real actions through without a warning.

**Missing:** the official testing pages do not show how to check a gate. A LangChain forum thread from July 2026 asks exactly this; the answer describes the pattern and names no tool for it.

**A safe default is small:** a 13-line fixture makes any unstubbed risky tool fail the test before it runs (`test_guard_stops_an_unstubbed_tool`). It covers sync tools only.

### agentevals

**Good at:** comparing a run with a reference, on messages (four modes) or on graph steps. It has a helper that reads the steps from a LangGraph thread, subgraphs and interrupts included. LangChain's docs recommend it.

**Result:** message matching accepted **every** faulty run in strict mode, and `wrong_gate` in all four modes. Step matching caught `no_gate`, but accepted `wrong_gate` and `ignores_reject`, because the helper records that a pause happened and drops what it asked.

Last release: July 2025.

### openevals

**Good at:** LLM judges and ready-made prompts, and simple matchers. Judges accept any LangChain model, so they can run locally.

**Result:** trajectory matching gave the same answers as agentevals. `exact_match` on our recorded events caught all three faults, but it also rejected the valid "rejected" run, since that differs from the reference.

**Use it** if the projects need a judge. Judge quality was not tested: that needs a real model.

### deepeval

**Good at:** many metrics, a pytest-style runner, `--repeat`, a pass rate. `ToolPermissionMetric` checks an allow or deny list with no model.

**Result:** both built-in tool metrics gave all three faulty runs a full score. `ToolCorrectnessMetric` gave the valid rejected run 0.33, because fewer tools ran. A 17-line custom metric answers the gate question.

**Limits:** `ToolCorrectnessMetric()` asks for an OpenAI key when created, even for uses that call no model; passing a dummy model avoids it. A single failed repeat fails the run: I found no pass-rate threshold in the command's options. The official baseline is a feature of the hosted service (`--official`), not tested because it needs an account.

### inspect-ai

**Good at:** serious model evaluation: repeated epochs, several ways to combine them, detailed logs, sandboxes, a fake model. Its approval policies can **block** tool calls: a policy rejecting risky tools stopped both real actions of a LangChain agent, and without it both ran.

**Result:** the gate check is a 6-line scorer. Trials and accuracy are built in. The command exited with 0 at 65% accuracy; I found no option that fails on a low score. `agentrial compare` says it reads Inspect logs; I did not test that.

**Limits:** its approval is Inspect's own. It does not see LangGraph pauses.

### promptfoo

**Good at:** YAML cases, many assertions, `--repeat`, a pass-rate threshold with an exit code, a 95% interval for repeated tests. Tool-order assertions work on OpenTelemetry traces.

**Result:** sending pauses as trace spans lets the built-in `trajectory:tool-sequence` catch all three faults. But it also failed the valid rejected run: it says "these steps must appear", not "if this tool runs, approval came first". A custom Python assertion got all five right.

**Limits:** needs Node. I found no comparison with a saved earlier run.

### pytest-evals

**Good at:** a thin layer over pytest: many tests store results, one test analyses them.

**Result:** works, but the check, the pass rate and the threshold are all our code. Last release: February 2025. Its dependency `pytest-harvest` gives pytest 9.2 warnings about features to be removed in pytest 10.

### LangSmith pytest support

**Good at:** linking ordinary pytest tests to hosted datasets, experiments and comparison pages.

**Result without an account:** tests run with `LANGSMITH_TEST_TRACKING=false`. In that mode `repetitions=5` **ran the test once**. With tracking on and no account, tests fail. `client.evaluate(..., upload_runs=False)` did 20 local repetitions.

**Watch out:** with `upload_runs=False` and a LangGraph agent as the target, the client still sent trace data to the configured LangSmith address (8 uploads, counted by a local stand-in server). With a plain function as the target it sent none. Hosted comparison was not tested because it needs an account.

### agentverify

Not in the plan's list. It is the closest thing to `trajcheck`, and the reason for my recommendation.

**Good at:**
- **Rules over a whole run:** `before`, `after`, `never`, `once_per`, with time limits. With our recorder, `before(event("approval", ...), call("cancel_order"), same=...)` got **all five scenarios right**, and its failure messages are excellent.
- **Record and replay** of model and tool calls. In replay no real action ran, including when the pause was inside the tool. By its docs, it also detects stale recordings and redacts secrets; I did not test those two.
- Repeated runs with a required pass rate, and a comparison of two result files with intervals.

**Limits:**
- `from_langgraph` reads messages only. It has **no pauses**, so the correct agent fails the gate rule. It also lists rejected calls as tool calls.
- Real tools run by default: with `MockLLM`, and while recording.
- `before` accepts a second run on one approval. Adding `once_per` catches it.
- `compare` exited with 0 after a drop from 85% to 65% in 20 runs each, which it called "no clear change". By its source, `compare` returns 0 whatever it finds.
- It is young: created April 2026, 8 GitHub stars, 3 contributors, version 1.0.3 released the day of this test. Its rules are marked provisional until 1.1. An open issue (#20) asks users which rules they need.

### agentrial

Not in the plan's list either. It covers planned gap 3.

**Result,** 50 trials each, baseline 88% (44 of 50, from an agent built to fail 5% of the time):

| Agent now | Pass rate | `snapshot check` | `compare` on plain pytest files |
|---|---|---|---|
| Same agent, other random seed | 94% | passes | passes |
| 10% faulty | 90% | passes | not run |
| 30% faulty | 68% | **passes** (p 0.085) | **fails** (p 0.021) |
| 40% faulty | 60% | fails (p 0.008) | not run |

The `snapshot check` miss at 30% is not a defect: it corrects for testing several things at once, and 50 trials cannot show every drop. `trajcheck` would face the same limit. The lucky seed matters too: the baseline agent was built to fail 5% and failed 12%.

**Limits:** its LangGraph adapter reported `success: True` for a run that had stopped at a pause, before any risky tool ran. A paused run must not count as success, so `trajectory.v1` has a separate `paused` status. It calls itself an alpha: 21 stars, 3 contributors.

## Other tools, read but not run

| Tool | What I read | Relevant finding |
|---|---|---|
| `langgraph-chat-agent-eval` 0.1.1 | Source, README | The only other tool found that handles pauses in LangGraph. It answers every pause with "y" and counts them; it does not check which tool was asked about. Has tool mocks, but skips a mock for an unknown tool silently. Needs a judge model. One release |
| `fasteval-langgraph` 2.2.5 | Part of the source | Can resume after a pause and mock nodes. I saw no gate check |
| `evalview` 0.9.3 | README, source search | Compares tool calls with saved baselines. No LangGraph pause handling found |
| `toolcallcheck` 0.2.0, `pytest-agent-check` 0.0.1, `pygent-test` 0.3.1 | Source search for "interrupt" and "approv" | No matches |
| `agentassay` 0.2.3 | Source search | No gate check found. AGPL licence, so not a dependency for an MIT project |

Seen in search results and not examined: `langwatch-scenario`, `pydantic-evals`, `strands-agents-evals`, `trulens`, `agentverity`, `agentproof`, `agentcheck`, `pytest-agent-evals`. `ragas` is in the plan's table but not in the M0 task, and was not examined.

Four web searches for an interrupt-aware gate checker found none. That is weak evidence: a private or new project could exist.

## Where I looked

- **Installed source** of the ten tools, searched for `interrupt`, `__interrupt__`, `langgraph`, approval, repeat and baseline features.
- **LangChain docs:** [unit testing](https://docs.langchain.com/oss/python/langchain/test/unit-testing), [evals](https://docs.langchain.com/oss/python/langchain/test/evals), [integration testing](https://docs.langchain.com/oss/python/langchain/test/integration-testing), [human in the loop](https://docs.langchain.com/oss/python/langchain/human-in-the-loop), [LangGraph testing](https://docs.langchain.com/oss/python/langgraph/test), [interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts), [LangSmith pytest](https://docs.langchain.com/langsmith/pytest), [forum thread 4071](https://forum.langchain.com/t/testing-agents-that-rely-on-human-interaction-interrupts-hitl/4071).
- **Inspect:** [approval](https://inspect.aisi.org.uk/approval.html), [agent bridge](https://inspect.aisi.org.uk/agent-bridge.html).
- **promptfoo:** [deterministic assertions](https://www.promptfoo.dev/docs/configuration/expected-outputs/deterministic), [command line](https://www.promptfoo.dev/docs/usage/command-line), [tracing](https://www.promptfoo.dev/docs/tracing).
- **[agentverify](https://github.com/simukappu/agentverify)** and **[agentrial](https://github.com/alepot55/agentrial)**: README and docs.
- **deepeval:** installed source and command help. Its docs pages did not download as text, so I did not read them.

## Recommendation

### Option A (recommended): a small library that does one thing

> Record what a LangGraph agent really did around a human pause, and fail the test if a risky tool ran without a matching approval or without a stub.

Build:

1. **Recorder** for LangGraph, including the cases the 34 lines miss: async, subgraphs, parallel calls, retries, several pauses, edits, pauses inside tools.
2. **Gate checks:** each risky run needs its own earlier approval, for the same tool and arguments; nothing runs after a rejection without a new approval.
3. **Fail-closed stubs:** a risky tool without a stub is an error, before it runs.
4. **A pytest fixture**, and an export of the events to `agentverify`'s format.

Use instead of building:

| Planned feature | Use |
|---|---|
| Record and replay of models | `agentverify` cassettes, or `vcrpy`, which LangChain's docs recommend |
| Other checks (order, arguments, cost, final answer) | `agentverify` |
| Trials, pass rates, baselines, `diff` | pytest plus `agentrial compare` |
| Judges | `openevals` |
| Command line, YAML cases, HTML viewer, GitHub Action | Drop them |

I would keep the gate check itself in `trajcheck` rather than depend on `agentverify` for it. It is about 14 lines, it must handle single-use approvals, edits and rejections together, and the dependency's rule API is still provisional.

**When to stop:** if, after the recorder is built, it is not clearly better than `prior_art/shared/recording.py`, choose option B.

### Option B: do not build a library

Put the 50 lines and the 13-line guard in a test helper shared by `mehmaan` and `shortlist`, use `agentverify` and `agentrial` for the rest, and offer pause recording to `agentverify` as a contribution. This is the least work, and a merged contribution is a fair interview story.

### Option C: the original plan

Not recommended. Most of it would copy tools that exist and, for statistics and replay, are ahead of what the plan describes.

### Risk in A and B

`agentverify` and `agentrial` are young, with few contributors. Both are MIT. Pin their versions, keep them as test-only dependencies, and keep our own event format so either can be replaced.
