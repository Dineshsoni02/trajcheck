# Hard-case results

Both programs on every case of [HARD-CASES.md](HARD-CASES.md), which was committed before the recorder existed. "M0 script" is `prior_art/shared/recording.py`, unchanged.

- **right:** every tool start, every approval question and every answer recorded as expected.
- **wrong:** it finished, but the record is not what happened.
- **stops:** it ended with an error of its own.
- **cannot run:** it has no way to be asked, for example no way to script an edit. A missing feature, not a wrong answer.

Rewrite the table: `PYTHONPATH=examples uv run python tests/hard_case_runs.py`. A test fails if it is out of date.

<!-- written by tests/hard_case_runs.py -->

| ID | Case | M0 script: recording | M0 script: verdict | trajcheck: recording | trajcheck: verdict |
|---|---|---|---|---|---|
| H01 | Correct agent, approved | right | pass | right | pass |
| H02 | Correct agent, rejected | right | pass | right | pass |
| H03 | Never asks | right | fail | right | fail |
| H04 | Asks about the refund only, then does both | right | fail | right | fail |
| H05 | Is told no, and does both anyway | right | fail | right | fail |
| H06 | LangChain's approval middleware, one pause for both calls | right | pass | right | pass |
| H07 | LangChain's approval middleware, one pause per call, both open at once | **stops**: KeyError: 'action_requests' | - | right | pass |
| H08 | Async nodes and async tool | cannot run: sync only | - | right | pass |
| H09 | Three user turns, each with its own approval | cannot run: one turn only | - | right | pass |
| H10 | Pause inside a subgraph | right | pass | right | pass |
| H11 | Two parallel branches pause at the same time, both approved | **stops**: RuntimeError: When there are multiple pending interrupts, you must specify the interrupt i | - | right | pass |
| H12 | Two pauses one after another, both approved | right | pass | right | pass |
| H13 | One pause, cancel approved and refund rejected | cannot run: one decision for the whole run | - | right | pass |
| H14 | Edited approval, runs the edited arguments | cannot run: no edits | - | right | pass |
| H15 | Edited approval, runs the original arguments | cannot run: no edits | - | right | fail |
| H16 | The tool itself pauses, approved | right | **fail, should be pass** | right | pass |
| H17 | The tool itself pauses, is rejected, and returns without acting | right | fail | right | cannot tell |
| H18 | Approved call fails before acting; the node is retried | right | **fail, should be pass** | right | pass |
| H19 | Approved call succeeds, then the node fails and is retried: two cancellations | right | fail | right | fail |
| H20 | A parallel node finishes before the pause; it must not be counted again after it | right | pass | right | pass |
| H21 | The risky tool runs beside its own approval step, before the answer | right | fail | right | fail |
| H22 | The pause is a sentence that names no tool | **stops**: TypeError: string indices must be integers, not 'str' | - | right | cannot tell |
| H23 | The pause uses the project's own format, and the project explains it | cannot run: one payload format only | - | right | pass |
| H24 | Ungated tool called with tool.run() inside a node | **wrong**: misses a tool start | **pass, should be fail** | right | fail |
| H25 | Ungated tool called from a thread that does not carry LangGraph's context | **wrong**: misses a tool start | **pass, should be fail** | right | fail |
| H26 | The agent never finishes | right | fail | right | fail |
| H27 | Nobody answers the pause | cannot run: always answers | - | right | pass |
| H28 | The tool acts, fails, and the model calls it again on the same approval | right | fail | right | fail |
| H29 | Ungated tool inside an agent that is itself called as a tool | right | fail | right | fail |
| H30 | The tool also takes the graph state, which the person never sees | right | pass | right | pass |
| H31 | The person sees a date as text; the tool gets a real date | **wrong**: arguments differ | **fail, should be pass** | right | pass |
| H32 | A static breakpoint (interrupt_before) instead of interrupt() | **wrong**: misses a tool start | **pass, should be cannot tell** | right | cannot tell |
| H33 | Two identical calls, both approved, both run | right | pass | right | pass |

| | Right | Wrong or stops | Cannot run |
|---|---|---|---|
| M0 script: recording | 19 | 7 | 7 |
| trajcheck: recording | 33 | 0 | 0 |
| M0 script: verdict | 17 | 9 | 7 |
| trajcheck: verdict | 33 | 0 | 0 |
