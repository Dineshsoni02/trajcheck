# Threat model

For a test library at M0. Nothing here runs in production or accepts data from strangers.

| Risk | Now | Later |
|---|---|---|
| A test performs a real action (refund, email) | Only the example agent exists; its "real" action is a line in a local file | The main risk of the recorder. An unstubbed risky tool must be an error before it runs |
| A check says "passed" when it cannot know | The schema separates `paused` from `completed`, and "unknown" from "nothing asked" | Checks must report "cannot tell" |
| Secrets or personal data saved in a trajectory | No function writes trajectories to disk | Redact before writing (M1) |
| A hostile trajectory file | Parsed as JSON and validated. No pickle, no code execution. No size limit | Add a limit if files from outside are ever read |
| Secrets in the repo | Gitleaks scans the full history in CI, and staged changes in an optional hook | Same |
| A bad dependency or CI action | Lockfile with hashes, `pip-audit` in CI, actions pinned to commit SHAs, read-only CI token, no CI secrets | Same |
| Comparison tools sending data out | Experiments run with telemetry off, no keys, and the network blocked on macOS | Do not point them at real data |
