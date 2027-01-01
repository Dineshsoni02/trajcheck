#!/usr/bin/env bash
# Usage: prior_art/run.sh <tool>     e.g. prior_art/run.sh agentevals
# Creates the tool's own environment, then runs its experiment with no API keys, a throwaway
# HOME and (on macOS) no network except localhost. Output goes to prior_art/<tool>/output.txt.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="$(dirname "$here")"
tool="${1:?usage: prior_art/run.sh <tool>}"
dir="$here/$tool"
[ -f "$dir/run.sh" ] || { echo "no experiment called '$tool'" >&2; exit 2; }

(cd "$dir" && uv sync --locked --quiet)
if [ -f "$dir/package-lock.json" ] && [ ! -d "$dir/node_modules" ]; then
  (cd "$dir" && npm ci --no-audit --no-fund --silent)
fi
rm -rf "$dir/work" "$here/.home"
mkdir -p "$dir/work" "$here/.home"

sandbox=()
if command -v sandbox-exec >/dev/null; then
  sandbox=(sandbox-exec -p '(version 1)(allow default)(deny network*)(allow network-outbound (remote ip "localhost:*"))(allow network-bind (local ip "localhost:*"))(allow network-inbound (local ip "localhost:*"))(allow network* (local unix-socket))')
  net="blocked except localhost (sandbox-exec)"
else
  net="NOT BLOCKED: sandbox-exec is not available on this system"
fi

{
  echo "# $tool | network: $net | API keys: none"
  cd "$dir"
  env -i PATH="$dir/.venv/bin:$dir/node_modules/.bin:$(dirname "$(command -v node || echo /usr/bin/node)"):/usr/bin:/bin" \
    HOME="$here/.home" TMPDIR="${TMPDIR:-/tmp}" LANG=en_US.UTF-8 NO_COLOR=1 COLUMNS=110 \
    PYTHONPATH="$root/examples:$here/shared" PYTHONDONTWRITEBYTECODE=1 \
    SHOP_LEDGER="$dir/work/ledger.jsonl" \
    LANGSMITH_TRACING=false \
    DEEPEVAL_TELEMETRY_OPT_OUT=1 PROMPTFOO_DISABLE_TELEMETRY=1 PROMPTFOO_DISABLE_UPDATE=1 \
    PROMPTFOO_DISABLE_REMOTE_GENERATION=1 \
    ${sandbox[@]+"${sandbox[@]}"} bash "$here/shared/steps.sh" "$dir/run.sh" 2>&1
} | sed -E -e $'s/\x1b\\[[0-9;?]*[a-zA-Z]//g' -e "s#$root#<project>#g" | tee "$dir/output.txt"
