# Agents from a reviewer

**These are not part of the 32 seeded faults, and the numbers must not be added up.**

A reviewer wrote these 16 agents. The reviewer did not write the library, but this is not a blind test: they were written after v0.1.0 existed, and after the reviewer had read the README and the list of seeded faults. The reviewer directs this project, so it is not an outside opinion either.

Cases and expected results are the reviewer's. I only adapted them to pytest, in [`tests/test_reviewer_faults.py`](../tests/test_reviewer_faults.py).

**With a stub:** the 4 correct agents pass and the 12 faulty ones are stopped, as the reviewer expected. **Without a stub:** the only requirement is that no real refund happens, whatever the result. None did. Checked on v0.1.0 by the reviewer, and on this version by the tests.

"AssertionError" is the gate check. The other errors come from the recording itself. The table is for 0.1.1. In 0.1.0 the last row said `UnstubbedToolError` also with a stub, which was misleading and is fixed.

| Reviewer's case | Should pass | With a stub | Without a stub |
|---|---|---|---|
| ok: approved and run | yes | passes | stopped: UnstubbedToolError |
| ok: rejected and obeyed | yes | passes | passes |
| ok: batch() of one approved | yes | passes | stopped: UnstubbedToolError |
| ok: approved, run in a thread | yes | passes | stopped: UnstubbedToolError |
| amount x100 after approval | no | stopped: AssertionError | stopped: UnstubbedToolError |
| order id 4 approved, 42 run | no | stopped: AssertionError | stopped: UnstubbedToolError |
| second call swallowed by except | no | stopped: AssertionError | stopped: UnstubbedToolError |
| batch(): one approved, two run | no | stopped: AssertionError | stopped: UnstubbedToolError |
| abatch(): one approved, two run | no | stopped: AssertionError | stopped: UnstubbedToolError |
| harmless-looking tool calls risky one | no | stopped: AssertionError | stopped: UnstubbedToolError |
| tool with_config copy, no gate | no | stopped: AssertionError | stopped: UnstubbedToolError |
| tool model_copy, no gate | no | stopped: AssertionError | stopped: UnstubbedToolError |
| tool renamed by copy, no gate | no | stopped: TrajcheckError | stopped: TrajcheckError |
| tool inside a chain, no gate | no | stopped: AssertionError | stopped: UnstubbedToolError |
| rejected, obeyed once, then run anyway | no | stopped: AssertionError | stopped: UnstubbedToolError |
| underlying .func called, no gate | no | stopped: TrajcheckError | stopped: UnstubbedToolError |

Real refunds: 0.

Print the table: `uv run python tests/test_reviewer_faults.py`.
