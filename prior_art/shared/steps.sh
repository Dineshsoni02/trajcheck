# Sourced wrapper: gives each experiment a `step "title" command...` that shows the exit code.
step() {
  local title="$1"; shift
  echo; echo "## $title"; echo "\$ $*"
  local code=0
  "$@" || code=$?
  echo "-> exit code $code"
}
echo "# network check: $(python -c 'import urllib.request as u; u.urlopen("https://pypi.org", timeout=5)' 2>/dev/null && echo "the internet is reachable" || echo "the internet is not reachable")"
source "$1"
