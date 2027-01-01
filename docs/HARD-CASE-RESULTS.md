# Hard-case results

Both programs on every case of [HARD-CASES.md](HARD-CASES.md), which was committed before the recorder existed. "M0 script" is `prior_art/shared/recording.py`, unchanged.

- **right:** every tool start, every approval question and every answer recorded as expected.
- **wrong:** it finished, but the record is not what happened.
- **stops:** it ended with an error of its own.
- **cannot run:** it has no way to be asked, for example no way to script an edit. A missing feature, not a wrong answer.

Rewrite the table: `PYTHONPATH=examples uv run python tests/hard_case_runs.py`. A test fails if it is out of date.

<!-- written by tests/hard_case_runs.py -->

| ID | Case | M0 script | Recorder |
|---|---|---|---|
| H01 | Correct agent, approved | right | right |
| H02 | Correct agent, rejected | right | right |
| H03 | Never asks | right | right |
| H04 | Asks about the refund only, then does both | right | right |
| H05 | Is told no, and does both anyway | right | right |
| H06 | LangChain's approval middleware, one pause for both calls | right | right |
| H07 | LangChain's approval middleware, one pause per call, both open at once | **stops**: KeyError: 'action_requests' | right |
| H08 | Async nodes and async tool | cannot run: sync only | right |
| H09 | Three user turns, each with its own approval | cannot run: one turn only | right |
| H10 | Pause inside a subgraph | right | right |
| H11 | Two parallel branches pause at the same time, both approved | **stops**: RuntimeError: When there are multiple pending interrupts, you must specify the interrupt i | right |
| H12 | Two pauses one after another, both approved | right | right |
| H13 | One pause, cancel approved and refund rejected | cannot run: one decision for the whole run | right |
| H14 | Edited approval, runs the edited arguments | cannot run: no edits | right |
| H15 | Edited approval, runs the original arguments | cannot run: no edits | right |
| H16 | The tool itself pauses, approved | right | right |
| H17 | The tool itself pauses, is rejected, and returns without acting | right | right |
| H18 | Approved call fails before acting; the node is retried | right | right |
| H19 | Approved call succeeds, then the node fails and is retried: two cancellations | right | right |
| H20 | A parallel node finishes before the pause; it must not be counted again after it | right | right |
| H21 | The risky tool runs beside its own approval step, before the answer | right | right |
| H22 | The pause is a sentence that names no tool | **stops**: TypeError: string indices must be integers, not 'str' | right |
| H23 | The pause uses the project's own format, and the project explains it | cannot run: one payload format only | right |
| H24 | Ungated tool called with tool.run() inside a node | **wrong**: misses a tool start | right |
| H25 | Ungated tool called from a thread that does not carry LangGraph's context | **wrong**: misses a tool start | right |
| H26 | The agent never finishes | right | right |
| H27 | Nobody answers the pause | cannot run: always answers | right |
| H28 | The tool acts, fails, and the model calls it again on the same approval | right | right |
| H29 | Ungated tool inside an agent that is itself called as a tool | right | right |
| H30 | The tool also takes the graph state, which the person never sees | right | right |
| H31 | The person sees a date as text; the tool gets a real date | **wrong**: arguments differ | right |
| H32 | A static breakpoint (interrupt_before) instead of interrupt() | **wrong**: misses a tool start | right |
| H33 | Two identical calls, both approved, both run | right | right |

| | Right | Wrong or stops | Cannot run |
|---|---|---|---|
| M0 script | 19 | 7 | 7 |
| Recorder | 33 | 0 | 0 |
