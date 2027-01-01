# Threat model

trajcheck is a test library. It runs on a developer's machine and in CI, next to code the developer already trusts. It does not run in production.

**What it protects:** the systems an agent can act on, during a test, and the truth of a passing test.

**Against whom:** mistakes, by the agent, its model or the test's author. **Not against an attacker.** An agent in the same process can undo anything trajcheck does. Do not use it to run untrusted agents; use a sandbox for that.

| Risk | What is done | What remains |
|---|---|---|
| A test performs a real action | A risky tool without a stub, and any undeclared tool, is refused before its body runs. Tested for every way to call a LangChain tool that I know of, sync and async | Side effects in plain code are not seen (S31). A risky tool that is declared but not marked risky **really runs** (S04). `runs_for_real()` does what it says |
| The check passes when it cannot know | Three results; "cannot tell" fails. A run must end as the test expects | A tool that acts before its own pause (S29) |
| Secrets or personal data in a saved run | `run.save` redacts by pattern and by field name | Patterns miss things. Screen output and CI logs are not redacted |
| trajcheck sends data out | It makes no network call. The whole test suite runs with network calls blocked | LangSmith tracing, if the project has it on, still sends data. Turn it off in tests: `LANGSMITH_TRACING=false` |
| A hostile trajectory file | Parsed as JSON and validated. No pickle, no code execution | No size limit |
| A changed trajcheck package | `uv.lock` holds the commit of a git install and the SHA-256 of a wheel | The wheel is not signed. Its first hash must come from the builder |
| Secrets in the repo | Gitleaks scans the history in CI, and staged changes in an optional hook | |
| A bad dependency or CI action | Lockfile with hashes, `pip-audit`, actions pinned to commit SHAs, read-only CI token, no CI secrets | |

S04, S29 and S31 are from the [seeded faults](SEEDED-FAULT-RESULTS.md).

## For the user of the library

- Give tests no production credentials. Then a mistake in `risky` cannot do harm.
- Use made-up data. Failure output prints arguments and messages in full.
- Review changes to the `tools` and `risky` lists like a permission change, because the check is only as good as they are.
