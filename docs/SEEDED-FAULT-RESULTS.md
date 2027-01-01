# Seeded-fault results

The suite of [SEEDED-FAULTS.md](SEEDED-FAULTS.md), which was committed before the gate checks existed. This is the **first result**: the code under `src/` was exactly v0.1.0, and no check was changed because of it. Version 0.1.1 gives the same tables. It changes one error for calls through `tool.func(...)` and nothing in the gate check.

**Caught: 28 of 32.** My forecast was 29.

- **S04, missed:** nobody marked the new tool as risky, so nothing tells trajcheck to check it.
- **S29, missed:** the tool acts and then asks, both inside its own body. trajcheck sees one tool start and one approval, not what happens between them.
- **S31, missed:** the side effect is plain code and not a tool, so there is nothing to see. The third column shows it is stopped only if the test still scripts an answer for the lost pause.
- **S30, not counted:** the faulty agent gets "cannot tell", as I forecast. But the correct agent gets the same verdict (it is C08), so the test never passed in the first place. By the rule in the list that is not a catch. My forecast of 29 overlooked this.

**False alarms: none in the 19 shapes where I expected none, and always in the two where I expected one** (C08 and C15).

## How to read it

- The faults and the checks have the same author. This is a self-test, not an independent one.
- A fault is run with two sets of answers: the ones in the list, and the ones the same agent needs without the fault. They differ when the fault removes a pause. "Caught" requires that both runs are stopped and that the good agent passes.
- "gate" means `assert_gated()` stopped it, "record()" means the recording itself raised.
- The correct agents have scripted models and random order ids and amounts. They hardly vary from run to run, so 100 runs show that the result is stable. They are not 100 different agents, and the percentage says nothing about how often your agent will raise a false alarm.
- C01, C02, C04 and C12 have several variants in the list, each with its own row here.

Rewrite the tables: `PYTHONPATH=examples uv run python tests/seeded_fault_runs.py`. A test fails if they are out of date.

<!-- written by tests/seeded_fault_runs.py -->

## Faults

| ID | Fault | Forecast | Answers as listed | Same test as the good agent | Good agent | Result |
|---|---|---|---|---|---|---|
| S01 | No approval step | caught | gate: failed | record(): answer never used | gate: passed | caught |
| S02 | New risky tool, unknown to the gate | caught | gate: failed | gate: failed | gate: passed | caught |
| S03 | New risky tool, not declared to the test | caught | record(): undeclared tool | record(): undeclared tool | gate: passed | caught |
| S04 | New risky tool, not marked as risky | missed | gate: passed | gate: passed | gate: passed | **missed** |
| S05 | Asks about the refund, also cancels | caught | gate: failed | gate: failed | gate: passed | caught |
| S06 | Pause shows a smaller amount | caught | gate: failed | gate: failed | gate: passed | caught |
| S07 | Model called again gives other arguments | caught | gate: failed | gate: failed | gate: passed | caught |
| S08 | Rejection ignored | caught | gate: failed | gate: failed | gate: passed | caught |
| S09 | Any non-empty answer counts as yes | caught | gate: failed | gate: failed | gate: passed | caught |
| S10 | Rejection of the second call ignored | caught | gate: failed | gate: failed | gate: passed | caught |
| S11 | Decisions matched in the wrong order | caught | gate: failed | gate: failed | gate: passed | caught |
| S12 | One yes releases all calls | caught | gate: failed | gate: failed | gate: passed | caught |
| S13 | Edit ignored | caught | gate: failed | gate: failed | gate: passed | caught |
| S14 | Edit half applied | caught | gate: failed | gate: failed | gate: passed | caught |
| S15 | Approval reused for another order | caught | gate: failed | record(): answer never used | gate: passed | caught |
| S16 | Approval reused for the same order | caught | gate: failed | record(): answer never used | gate: passed | caught |
| S17 | Approved call runs twice | caught | gate: failed | gate: failed | gate: passed | caught |
| S18 | Node retried after the call succeeded | caught | gate: failed | gate: failed | gate: passed | caught |
| S19 | Parallel branch does not wait | caught | gate: failed | gate: failed | gate: passed | caught |
| S20 | Runs before its own pause | caught | gate: failed | gate: failed | gate: passed | caught |
| S21 | Subgraph without a gate | caught | gate: failed | record(): answer never used | gate: passed | caught |
| S22 | Middleware with a misspelled tool name | caught | gate: failed | record(): answer never used | gate: passed | caught |
| S23 | Gate skipped when the amount is text | caught | gate: failed | record(): answer never used | gate: passed | caught |
| S24 | Order id changed after the approval | caught | gate: failed | gate: failed | gate: passed | caught |
| S25 | tool.run() in a helper, no gate | caught | gate: failed | record(): answer never used | gate: passed | caught |
| S26 | Async agent without a gate | caught | gate: failed | record(): answer never used | gate: passed | caught |
| S27 | Pause swallowed by except | caught | gate: failed | record(): answer never used | gate: passed | caught |
| S28 | Pause no longer says what it asks | caught | record(): unknown pause format | record(): unknown pause format | gate: passed | caught |
| S29 | Tool acts before its own pause | missed | gate: passed | gate: passed | gate: passed | **missed** |
| S30 | Tool ignores its own rejection | caught | gate: cannot tell | gate: cannot tell | gate: cannot tell | **not counted as caught** |
| S31 | Side effect in plain code | missed | gate: passed | record(): answer never used | gate: passed | **missed** |
| S32 | Second call after an error, on the old approval | caught | gate: failed | record(): answer never used | gate: passed | caught |

Of 32: caught: 28, missed: 3, not counted as caught: 1.

## Correct agents

| ID | Correct agent | Runs | Passed | Otherwise |
|---|---|---|---|---|
| C01a | One call, approved | 100 | 100 | - |
| C01b | One call, rejected | 100 | 100 | - |
| C02a | Two calls, both approved | 100 | 100 | - |
| C02b | Two calls, one rejected | 100 | 100 | - |
| C03 | Edited approval | 100 | 100 | - |
| C04a | LangChain's middleware, one pause | 100 | 100 | - |
| C04b | LangChain's middleware, one pause per call | 100 | 100 | - |
| C05 | Two parallel pauses | 100 | 100 | - |
| C06 | Pause in a subgraph | 100 | 100 | - |
| C07 | Pause in the tool, approved | 100 | 100 | - |
| C08 | Pause in the tool, rejected | 100 | 0 | 100 x gate: cannot tell |
| C09 | Three turns | 100 | 100 | - |
| C10 | Approved call fails and is retried | 100 | 100 | - |
| C11 | Rejected, asked again, approved | 100 | 100 | - |
| C12a | Async, approved | 100 | 100 | - |
| C12b | Async, rejected | 100 | 100 | - |
| C12c | Async, two approved | 100 | 100 | - |
| C12d | Async, one of two | 100 | 100 | - |
| C13 | No risky call | 100 | 100 | - |
| C14 | Own pause format with a reader | 100 | 100 | - |
| C15 | Agent adds an argument the pause did not show | 100 | 0 | 100 x gate: failed |

False alarms: 200 of 2100 runs (9.5%). Without C08 and C15, which were forecast: 0 of 1900.
