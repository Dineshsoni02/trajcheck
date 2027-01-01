# Experiments behind docs/PRIOR_ART.md

One command per tool, from the repo root:

```bash
prior_art/run.sh langchain_native
prior_art/run.sh agentevals
prior_art/run.sh openevals
prior_art/run.sh deepeval
prior_art/run.sh inspect_ai
prior_art/run.sh promptfoo         # needs Node; about 90 seconds and 700 MB
prior_art/run.sh pytest_evals
prior_art/run.sh langsmith
prior_art/run.sh agentverify
prior_art/run.sh agentrial
```

Each command installs the tool into `prior_art/<tool>/.venv` from its lockfile (this needs the network), runs the experiment with no API keys and no network except localhost, and overwrites `prior_art/<tool>/output.txt`. Network blocking works on macOS only; the first line of the output says if it was active.

Some steps are meant to fail, for example a gate that should reject a worse agent. So the script itself exits with 0, and each step's exit code is in the output.

The code all tools share is in `shared/recording.py`. The agent is in `examples/shop_agent/`.

Delete all environments: `rm -rf prior_art/*/.venv prior_art/*/node_modules prior_art/*/work prior_art/.home`
