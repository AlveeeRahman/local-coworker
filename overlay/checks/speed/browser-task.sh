#!/usr/bin/env bash
# Time one browser task through the agent.
#
#   browser-task.sh LABEL [hermes options...]
#   browser-task.sh qwen4-low -m Qwen4-35B-A3B-UD-IQ4_XS --reasoning low
#
# Prints one line with the exit status and the wall time, then the end of the answer.
# Output goes to results/LABEL.{out,err,time} beside this script.
set -uo pipefail
if (( $# < 1 )); then
  echo "usage: browser-task.sh LABEL [hermes options...]" >&2
  exit 2
fi
here="$(cd -- "$(dirname -- "$(readlink -f -- "$0")")" && pwd -P)"
home="${HERMES_HOME:-$(cd -- "$here/../.." && pwd -P)}"
label="$1"; shift
task='Use the Playwright browser tools only. Open https://example.com, click the link on that page, and reply with the main heading of the page you land on. Do not use the terminal, web_search or any other tool.'
mkdir -p "$here/results"
start=$(date +%s.%N)
timeout 900 "$home/bin/coworker" -z "$task" "$@" > "$here/results/$label.out" 2> "$here/results/$label.err"
status=$?
end=$(date +%s.%N)
awk -v label="$label" -v status="$status" -v start="$start" -v end="$end" \
  'BEGIN { printf "%s status=%d wall=%.1fs\n", label, status, end - start }' | tee "$here/results/$label.time"
tail -c 600 "$here/results/$label.out"
exit "$status"
