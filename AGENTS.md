# Notes for coding agents

- The scope is small on purpose. Do not add trials, baselines, judges, record/replay, a command line or a viewer. Reasons: `docs/PRIOR_ART.md` and `docs/DECISIONS.md`.
- Before finishing, run: `uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`.
- Tests must pass with no API key and no network.
- Look up current docs before using a library API.
- Every number in a document needs the command that produced it. If it was not measured, say so.
- Synthetic data only. Never commit secrets.
- Put test-case IDs in test names, for example `test_T_REC_10_...`.
- Changing `src/trajcheck/schema.py` changes a file format. Update `docs/SCHEMA.md`, then run `uv run python tests/write_json_schema.py`.
- `prior_art/` is evidence, not product code. Nothing in `src/` may import it. Its tools never become dependencies of `trajcheck` by accident.
- Turn on the secret check once per clone: `git config core.hooksPath .githooks` (needs `gitleaks`).
- No AI attribution in commits.
- Only `src/trajcheck/_langgraph.py` may import LangGraph, or LangChain internals. Run the version matrix after changing it.
- Do not edit the lists in `docs/HARD-CASES.md` or `docs/SEEDED-FAULTS.md` without a dated note in them.
