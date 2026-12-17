#!/usr/bin/env bash
# Run the kit's command line from wherever the kit folder is.
set -euo pipefail
here="$(cd -- "$(dirname -- "$(readlink -f -- "$0")")" && pwd -P)"
python="${KIT_PYTHON:-python3}"
# -I: nothing from the current folder, PYTHONPATH or the user's site-packages is importable.
exec "$python" -I "$here/kit/__main__.py" "$@"
