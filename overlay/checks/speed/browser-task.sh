#!/usr/bin/env bash
# usage: run.sh <label> [extra hermes args...]
label="$1"; shift
task='Use the Playwright browser tools only. Open https://example.com, click the link on that page, and reply with the main heading of the page you land on. Do not use the terminal, web_search or any other tool.'
start=$(date +%s.%N)
mkdir -p results
timeout 900 hermes-coworker -z "$task" "$@" > "results/$label.out" 2> "results/$label.err"
rc=$?
end=$(date +%s.%N)
echo "$label rc=$rc wall=$(echo "$end - $start" | bc)s" | tee "results/$label.time"
tail -c 600 "results/$label.out"
