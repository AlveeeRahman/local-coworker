# long-run-ops

Resume, verify and watch long-running jobs by proving a progress counter is advancing —
not by trusting that a process is alive.

## Why

Long jobs fail quietly. A generation daemon whose model server died keeps a process
resident, a port open and a systemd unit `active` while producing nothing. Every liveness
signal reads green. The failure this skill prevents is reporting "it's running" when the
honest answer is "I never checked whether any work landed."

## Contents

| Path | What it is |
|---|---|
| `SKILL.md` | The workflow: find a metric, sample it twice, reconcile the surfaces, restart safely, report |
| `scripts/progress_probe.py` | Samples a progress counter twice and reports the delta, rate and ETA |
| `scripts/truth_check.py` | Probes every status surface at once and prints where they disagree |
| `references/status-surfaces.md` | Catalogue of how each status surface lies, and the command that exposes it |
| `references/restart-ordering.md` | Checkpoint validation, resume-vs-restart, readiness gates, reboot survival |
| `references/resource-contention.md` | VRAM/RAM/disk arithmetic, and dependency-install preflight against a running job |
| `evals/evals.json` | Test prompts |
| `expected_outputs/` | Sample outputs of both scripts, with names and paths changed |

## Usage

Check whether a job is actually progressing:

```bash
python3 scripts/progress_probe.py --file-lines out/records.jsonl \
    --total 5000 --interval 300 --unit-seconds 96 --label nightly-import
```

Exit code 0 means progress was observed, 1 means none was — usable as a CI or watchdog
gate. Metric sources: `--file-lines`, `--json-key PATH:dotted.key`,
`--log-matches PATH:REGEX`, `--command`.

Find out which status surface is lying:

```bash
python3 scripts/truth_check.py --user --unit nightly-import.service \
    --pidfile run/import.pid --lockfile run/import.lock --log logs/import.log --port 8080
```

Exit code 0 means the surfaces agree, 1 means disagreements were found and printed.

## Requirements

Python 3.8+, standard library only. `truth_check.py` reads `/proc` and shells out to
`systemctl`, so its systemd and lockfile-holder checks are Linux-specific; the log, port
and pidfile checks work anywhere.
