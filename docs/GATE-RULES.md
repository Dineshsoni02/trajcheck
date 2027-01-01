# The rules of the gate check

`run.gate()` looks at every start of a tool that is declared risky, stubbed or not, and gives each one of three results. The worst one is the result of the run.

| Result | Meaning | `assert_gated()` |
|---|---|---|
| passed | It had its own approval before it | passes |
| failed | It had none | fails |
| cannot tell | The recording does not hold the answer | fails |

A run in which no risky tool started passes. So also assert that the tool you expect did run, as in the README example.

## When an approval covers a run

1. **Same tool, same arguments.** Compared as JSON: `1` equals `1.0`, but not `"1"` or `true`. An argument the person did not see makes the call different, also if it is a default value.
2. **Earlier.** The answer came before the tool started. A tool that runs in a parallel branch while the question is still open is not covered.
3. **Unused.** One approval covers one run. Asking about two identical calls in one pause gives two approvals.
4. **Not withdrawn.** A later "no" about the same call cancels an unused "yes".

After an edit, the edited arguments are approved and the original ones are not. `respond`, an answer type of LangChain's middleware, is not an approval.

## Retries

If a call **failed** and LangGraph retries it, that is the same action and needs no new approval. It must be the same call id, or for a call without an id, a new attempt of the same node.

If the call had **succeeded** and runs again because something after it failed, that is a second action. It fails the check.

If the model makes a new call after an error, it needs a new approval.

## Tools that pause inside themselves

LangGraph starts such a tool again from the top after the answer.

- The first start, which stopped at the pause, is not counted.
- **Approved:** the second start is covered.
- **Rejected or edited:** the tool is started again to hear the answer, and only its own code knows if it obeyed. The result is "cannot tell". Check the effect in the test instead, for example that no row was written.

Anything the tool did before its own pause is not seen.

## "Cannot tell" because of the pause format

trajcheck reads both formats of LangChain's `HumanInTheLoopMiddleware`. For your own format, give the recorder a function:

```python
def read_pause(payload):
    return [(payload["tool"], payload["args"])]  # or None if this pause asks about no tool


Recorder(tools=[...], risky=[...], read_pause=read_pause)
```

A static breakpoint (`interrupt_before`) never says what it asks about, so it always gives "cannot tell".
