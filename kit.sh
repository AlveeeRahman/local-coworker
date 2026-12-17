#!/usr/bin/env bash
# Run the kit's command line from wherever the kit folder is.
set -euo pipefail
here="$(cd -- "$(dirname -- "$(readlink -f -- "$0")")" && pwd -P)"
python="${KIT_PYTHON:-python3}"
exec env PYTHONPATH="$here${PYTHONPATH:+:$PYTHONPATH}" "$python" -m kit "$@"
