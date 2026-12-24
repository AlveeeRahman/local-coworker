#!/usr/bin/env bash
# Local Coworker installer.
#
#   ./install.sh                 ask a few questions, then install
#   ./install.sh --dry-run       show what would be done and change nothing
#   ./install.sh --yes           take every default, ask nothing
#   ./install.sh --answers FILE  read the answers from a JSON or TOML file
#   ./install.sh --help          every option
#
# Needs: Linux, bash, Python 3.9 or newer, git and curl. It never runs sudo.
# Everything goes into one folder (default ~/coworker) plus links in ~/.local/bin.

# The whole script is one function, so a partly downloaded copy runs nothing.
main() {
  set -euo pipefail
  local here python version
  here="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd -P)"

  if [[ "$(uname -s)" != "Linux" ]]; then
    echo "error: this installer supports Linux. This is $(uname -s)." >&2
    exit 1
  fi
  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    echo "error: do not run this as root. It installs into your home folder." >&2
    exit 1
  fi
  python=""
  for candidate in "${LOCAL_COWORKER_PYTHON:-${LOCAL_COWORKER_PYTHON:-}}" python3 python3.13 python3.12 python3.11 python3.10 python3.9; do
    [[ -n "$candidate" ]] || continue
    if command -v "$candidate" >/dev/null 2>&1 &&
       "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
      python="$candidate"
      break
    fi
  done
  if [[ -z "$python" ]]; then
    echo "error: Python 3.9 or newer was not found. On Ubuntu: sudo apt install python3" >&2
    exit 1
  fi
  for tool in git curl; do
    if ! command -v "$tool" >/dev/null 2>&1; then
      echo "error: $tool is needed. On Ubuntu: sudo apt install $tool" >&2
      exit 1
    fi
  done
  if [[ ! -f "$here/src/local_coworker/cli.py" ]]; then
    echo "error: run install.sh from inside the Local Coworker folder (src/ is missing next to it)." >&2
    exit 1
  fi
  version="$("$python" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
  echo "Local Coworker installer (Python $version)"
  export LOCAL_COWORKER_PYTHON="$python"
  # -I: nothing from the current folder, PYTHONPATH or the user's site-packages is importable.
  exec "$python" -I "$here/src/local_coworker/__main__.py" install "$@"
}

main "$@"
