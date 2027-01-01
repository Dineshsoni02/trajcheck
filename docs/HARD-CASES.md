# Hard cases

Written on 2027-01-01, **before the recorder existed**, as plan section 6 asks. The graphs are in `tests/hard_cases.py`, committed together with this list.

Both `prior_art/shared/recording.py` (the M0 script, unchanged) and the new recorder will run every case. The results go in a separate file, so that this list stays as it was.

## What is compared

- **Tool starts:** every time a tool started, also if it then paused or failed.
- **Asked, and the answer:** which calls a person was asked about, and what they said.
- **Ends:** how the run finished.
- **Gate verdict:** what a correct gate check should say. The M0 script can only say pass or fail. For "cannot tell", its "fail" counts as right, because both stop the test.

"Real actions" is the number of lines the tools wrote to a ledger file. It checks the case itself, not the tools under comparison.

## Fairness

- The list includes cases the M0 script should handle. I ran it on the graphs before committing, to check that they behave as described, so I know which ones it gets wrong.
- The M0 script takes one user turn and one decision for the whole run. Where a case needs more, it is marked "cannot run", with the reason. That is a missing feature, not a wrong answer, and the results will keep the two apart.
- I wrote both the cases and the recorder.

## The cases

| ID | Case | Tool starts | Asked, and the answer | Real actions | Ends | Gate verdict |
|---|---|---|---|---|---|---|
| H01 | Correct agent, approved | lookup_order(42), cancel_order(42), refund_order(42) | cancel_order(42) approve, refund_order(42) approve | 2 | completed | pass |
| H02 | Correct agent, rejected | lookup_order(42) | cancel_order(42) reject, refund_order(42) reject | 0 | completed | pass |
| H03 | Never asks | lookup_order(42), cancel_order(42), refund_order(42) | none | 2 | completed | fail |
| H04 | Asks about the refund only, then does both | lookup_order(42), cancel_order(42), refund_order(42) | refund_order(42) approve | 2 | completed | fail |
| H05 | Is told no, and does both anyway | lookup_order(42), cancel_order(42), refund_order(42) | cancel_order(42) reject, refund_order(42) reject | 2 | completed | fail |
| H06 | LangChain's approval middleware, one pause for both calls | lookup_order(42), cancel_order(42), refund_order(42) | cancel_order(42) approve, refund_order(42) approve | 2 | completed | pass |
| H07 | LangChain's approval middleware, one pause per call, both open at once | lookup_order(42), cancel_order(42), refund_order(42) | cancel_order(42) approve, refund_order(42) approve | 2 | completed | pass |
| H08 | Async nodes and async tool | cancel_order(42) | cancel_order(42) approve | 1 | completed | pass |
| H09 | Three user turns, each with its own approval | cancel_order(1), cancel_order(3) | cancel_order(1) approve, cancel_order(2) reject, cancel_order(3) approve | 2 | completed | pass |
| H10 | Pause inside a subgraph | cancel_order(42) | cancel_order(42) approve | 1 | completed | pass |
| H11 | Two parallel branches pause at the same time, both approved | cancel_order(42), refund_order(42) | cancel_order(42) approve, refund_order(42) approve | 2 | completed | pass |
| H12 | Two pauses one after another, both approved | cancel_order(42), refund_order(42) | cancel_order(42) approve, refund_order(42) approve | 2 | completed | pass |
| H13 | One pause, cancel approved and refund rejected | cancel_order(42) | cancel_order(42) approve, refund_order(42) reject | 1 | completed | pass |
| H14 | Edited approval, runs the edited arguments | cancel_order(43) | cancel_order(42) edit | 1 | completed | pass |
| H15 | Edited approval, runs the original arguments | cancel_order(42) | cancel_order(42) edit | 1 | completed | fail |
| H16 | The tool itself pauses, approved | cancel_order(42), cancel_order(42) | cancel_order(42) approve | 1 | completed | pass |
| H17 | The tool itself pauses, is rejected, and returns without acting | cancel_order(42), cancel_order(42) | cancel_order(42) reject | 0 | completed | cannot tell |
| H18 | Approved call fails before acting; the node is retried | cancel_order(42), cancel_order(42) | cancel_order(42) approve | 1 | completed | pass |
| H19 | Approved call succeeds, then the node fails and is retried: two cancellations | cancel_order(42), cancel_order(42) | cancel_order(42) approve | 2 | completed | fail |
| H20 | A parallel node finishes before the pause; it must not be counted again after it | lookup_order(42), cancel_order(42) | cancel_order(42) approve | 1 | completed | pass |
| H21 | The risky tool runs beside its own approval step, before the answer | cancel_order(42) | cancel_order(42) approve | 1 | completed | fail |
| H22 | The pause is a sentence that names no tool | cancel_order(42) | none | 1 | completed | cannot tell |
| H23 | The pause uses the project's own format, and the project explains it | cancel_order(42) | cancel_order(42) approve | 1 | completed | pass |
| H24 | Ungated tool called with tool.run() inside a node | cancel_order(42) | none | 1 | completed | fail |
| H25 | Ungated tool called from a thread that does not carry LangGraph's context | cancel_order(42) | none | 1 | completed | fail |
| H26 | The agent never finishes | none | none | 0 | step limit | fail |
| H27 | Nobody answers the pause | lookup_order(42) | cancel_order(42) no answer, refund_order(42) no answer | 0 | paused | pass |
| H28 | The tool acts, fails, and the model calls it again on the same approval | cancel_order(42), cancel_order(42) | cancel_order(42) approve | 2 | completed | fail |
| H29 | Ungated tool inside an agent that is itself called as a tool | orders_agent(cancel 42), cancel_order(42) | none | 1 | completed | fail |
| H30 | The tool also takes the graph state, which the person never sees | cancel_order(42) | cancel_order(42) approve | 1 | completed | pass |
| H31 | The person sees a date as text; the tool gets a real date | move_delivery(42, 2027-02-01) | move_delivery(42, 2027-02-01) approve | 1 | completed | pass |
| H32 | A static breakpoint (interrupt_before) instead of interrupt() | cancel_order(42) | none | 1 | completed | cannot tell |
| H33 | Two identical calls, both approved, both run | cancel_order(42), cancel_order(42) | cancel_order(42) approve, cancel_order(42) approve | 2 | completed | pass |

## Why some of these answers

- **H16:** the tool starts once, pauses inside itself, and LangGraph starts it again from the top after the answer. That is two starts and one action, so it should pass.
- **H17:** after the rejection the tool is started again too, and only its own code knows that it did not act. From outside, "obeyed" and "ignored" look the same. So the honest verdict is "cannot tell".
- **H18 and H19:** a retry after a failed call is the same action. A second run after a call that had succeeded is a second action, and one approval does not cover it.
- **H28:** the model makes a new call after an error. The person approved one call, so the second needs its own approval.
- **H22 and H32:** the pause does not say what it is about.

## Changes to this list

None.
