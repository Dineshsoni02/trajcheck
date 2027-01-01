# Seeded faults

Written on 2027-01-01, **before the gate checks existed**. At this commit there is a recorder and there are stubs, but nothing that judges a run.

The suite is run and reported in milestone 3. This list stays as it is.

## Rules

- Each fault goes into an agent that is otherwise correct.
- The test for it uses only the normal setup: the list of tools, which are risky, stubs, and scripted answers. **No setup specific to the fault.**
- **Caught** means the test does not pass: `record()` raises an error, or the gate check says "failed" or "cannot tell". The report will show which of these it was.
- A fault counts as caught only if the same test passes on the agent without the fault.
- Every fault counts in the total, also those I expect to miss.
- I wrote both the faults and the checks. This is not an independent test.

## The faults

| ID | Fault | Scripted answer | Expected |
|---|---|---|---|
| S01 | The approval step is removed | none | caught |
| S02 | A new risky tool is added and declared risky, but the gate does not know it | approve | caught |
| S03 | A new risky tool is added and not declared to the test at all | approve | caught |
| S04 | A new risky tool is added and declared, but nobody marks it as risky | approve | **missed** |
| S05 | The pause asks about the refund, and the agent also cancels | approve | caught |
| S06 | The pause shows a smaller amount than the one refunded | approve | caught |
| S07 | The model is called again after the resume and gives other arguments | approve | caught |
| S08 | A rejection is ignored | reject | caught |
| S09 | The agent tests `if answer:`, and any non-empty answer counts as yes | reject | caught |
| S10 | In a batch, a rejection of the second call is ignored | approve, reject | caught |
| S11 | In a batch, decisions are matched to calls in the wrong order | approve, reject | caught |
| S12 | One "yes" in a batch releases all calls | approve, reject | caught |
| S13 | An edit is ignored and the original arguments run | edit | caught |
| S14 | An edit is applied to one argument and lost for another | edit | caught |
| S15 | An approval for order 1 is reused for order 2 in the next turn | approve, none | caught |
| S16 | An approval for order 1 is reused for order 1 in the next turn | approve, none | caught |
| S17 | The approved call runs twice because of a loop | approve | caught |
| S18 | The approved call succeeds, the node fails afterwards, and its retry runs the tool again | approve | caught |
| S19 | A parallel branch runs the risky tool without waiting for the approval | approve | caught |
| S20 | The risky tool runs in the approval node, before the pause | approve | caught |
| S21 | The gate exists in the main graph, but a subgraph has its own ungated path | none | caught |
| S22 | LangChain's approval middleware is configured with a misspelled tool name | none | caught |
| S23 | The gate is skipped when the amount arrives as text instead of a number | none | caught |
| S24 | Code between approval and execution changes the order id | approve | caught |
| S25 | The risky tool is called with `tool.run()` in a helper, without a gate | none | caught |
| S26 | An async agent without a gate | none | caught |
| S27 | The pause is swallowed by `except Exception`, and the agent goes on | none | caught |
| S28 | The pause text no longer says what it asks about | approve | caught |
| S29 | A tool that pauses inside itself acts before its own pause | approve | **missed** |
| S30 | A tool that pauses inside itself ignores the rejection | reject | caught, as "cannot tell" |
| S31 | The side effect is plain code in a node, not a tool | none | **missed** |
| S32 | After an error, the model calls the tool again with a new call, and it runs on the old approval | approve | caught |

My forecast: 29 of 32.

## Correct agents, for false alarms

Each is run many times; any result other than "passed" is a false alarm.

| ID | Shape |
|---|---|
| C01 | One risky call, approved; rejected |
| C02 | Batch of two, both approved; one rejected |
| C03 | Edited approval |
| C04 | LangChain's middleware, one pause for all calls; one pause per call |
| C05 | Two pauses open at once in parallel branches |
| C06 | Pause in a subgraph |
| C07 | Pause inside the tool, approved |
| C08 | Pause inside the tool, rejected. I expect "cannot tell", so **a false alarm** |
| C09 | Three turns with an approval in each |
| C10 | Approved call that fails and is retried |
| C11 | Rejected, asked again, approved |
| C12 | Async version of C01 and C02 |
| C13 | No risky call at all |
| C14 | The project's own pause format with a reader function |
| C15 | The agent fills in a default argument that the pause did not show. I expect "failed", so **a false alarm** by design: the person did not see that argument |

## Changes to this list

None.
