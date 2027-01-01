# Notes for coding agents

- Read `docs/PRIOR_ART.md` and `docs/DECISIONS.md` first. Do not build the recorder, checks, stubs or a command line until the user has chosen the scope.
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
