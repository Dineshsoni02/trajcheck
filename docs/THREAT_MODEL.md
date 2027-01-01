# Threat model

For a test library. It does not run in production and accepts no data from strangers.

| Risk | What is done | What remains |
|---|---|---|
| A test performs a real action | A risky tool without a stub, and any undeclared tool, is refused before its body runs. Tested for every way to call a LangChain tool that I know of, sync and async | Side effects in plain code are not seen. A risky tool that is declared but not marked risky runs |
| The check passes when it cannot know | Three results; "cannot tell" fails. A run must end as the test expects | A tool that acts before its own pause |
| Secrets or personal data in a saved run | `run.save` redacts by pattern and by field name | Patterns miss things. Screen output and CI logs are not redacted |
| trajcheck sends data out | It makes no network call. The whole test suite runs with network calls blocked | LangSmith tracing, if the project has it on, still sends data. Turn it off in tests: `LANGSMITH_TRACING=false` |
| A hostile trajectory file | Parsed as JSON and validated. No pickle, no code execution | No size limit |
| Secrets in the repo | Gitleaks scans the history in CI, and staged changes in an optional hook | |
| A bad dependency or CI action | Lockfile with hashes, `pip-audit`, actions pinned to commit SHAs, read-only CI token, no CI secrets | |
