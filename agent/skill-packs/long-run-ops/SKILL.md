---
name: long-run-ops
description: Resume, verify, and watch long-running jobs — training runs, generation daemons, batch pipelines, scrapers, systemd services — by proving a progress counter is actually advancing rather than trusting that a process is alive. Use this whenever someone asks if a job is "still running", "actually working", "stuck", "alive", or "how far along" it is; whenever they want one restarted, resumed, or recovered after a reboot, crash, or OOM; whenever a status script, dashboard, journal, or log tail disagrees with the process table; whenever a lockfile or pidfile is left behind; or whenever they ask you to keep watching one. Trigger on the plain-language forms too — "is it still going?", "did it survive the restart?", "the log looks empty", "it says stopped but I think it's fine", "make sure it doesn't die overnight" — even when the words monitor, daemon, or service never appear.
---

# Long-running job operations

Long jobs fail quietly. They keep a process resident, a port open and a unit `active`
while producing nothing — blocked on a dead upstream, spinning on a rejected batch, or
writing to a file nobody is reading. The failure mode this skill exists to prevent is
reporting "it's running" when the honest answer is "I never checked whether any work
landed."

## The rule

**Liveness is not progress.** A PID, an open port, `systemctl is-active`, GPU
utilisation and a warm log file all tell you the supervisor has not given up. None of
them tell you a unit of work completed.

Answer "is it working?" only with a **delta on a monotonic counter, measured across two
points in time**. If you have not sampled the same number twice, you do not yet have an
answer — say so rather than reaching for a proxy.

This matters because the proxies are convincing. A generation daemon whose model server
died will sit in `poll → retry → sleep` forever: process alive, unit active, CPU busy,
zero output. Every liveness signal reads green.

## Step 1 — Find the progress metric

Before touching the job, identify one number that increases only when real work is
committed. Ranked by how hard it is to fake:

1. **Count of committed output records** — `wc -l out.jsonl`, table row count, files in
   an output directory. Strongest, because it counts the actual deliverable.
2. **A checkpoint or progress file the job maintains** — `progress.json`, `state.json`,
   a resume marker. Strong, but confirm the job writes it *after* finishing a unit; some
   write on dispatch, which counts attempts, not successes.
3. **Log lines matching a completion pattern** — `kept `, `saved`, `step 1234`. Usable,
   but logs buffer, rotate and truncate.
4. **Output file mtime** — weakest. Proves a write happened, not that a unit finished.

Never use CPU%, GPU utilisation, memory, an open port, a PID, or unit state as the
metric. Those are step 3's cross-checks, not the measurement.

Record the **denominator** too — target total, remaining, per-class breakdown — so you
can report position and an ETA rather than a bare delta.

## Step 2 — Sample it twice

```bash
python3 scripts/progress_probe.py --json-key run/progress.json:records_total \
    --total 5000 --interval 600 --unit-seconds 90
```

`progress_probe.py` reads the metric, waits, reads again, and prints before → after,
delta, rate and ETA. It accepts `--file-lines`, `--json-key PATH:dotted.key`,
`--log-matches PATH:REGEX` or `--command`, so it covers all four metric types above.
Exit code 0 means progress was observed, 1 means none was — usable directly as a gate.

**Choosing the interval is the part people get wrong.** The window has to be long enough
that one slow work item cannot produce a false zero. Use at least **twice the p90 time
per unit**. If you don't know that number, read the timestamps on the last ~20 completion
lines in the log and take the spread; `--unit-seconds` will warn you when the window is
too tight to be conclusive.

A single zero delta is a question, not an answer. Two consecutive zeros across a window
of at least 2× the expected unit time is a stall worth escalating.

## Step 3 — Reconcile the status surfaces before quoting one

Status surfaces lie in a small number of predictable ways, and you will meet them
repeatedly on the same machine. `scripts/truth_check.py` probes them all at once and
prints the disagreements:

```bash
python3 scripts/truth_check.py --user --unit nightly-import.service \
    --pidfile run/import.pid --lockfile run/import.lock --log logs/import.log --port 8080
```

The recurring lies, in short:

| Surface | How it lies | Check |
|---|---|---|
| pidfile status script | reports "stopped" for a healthy job, because systemd never writes the pidfile the script reads | compare with the unit's `MainPID` |
| `journalctl -u X -f` | silent, because the unit redirects `StandardOutput=append:/some/file` | grep the unit for `StandardOutput`/`StandardError` **before** recommending journalctl |
| leftover lockfile | looks like a crash; an `flock` is released by the kernel on exit, so the path outliving the process is harmless | find the holder via `/proc/*/fd`, not the file's existence |
| wrapper "exited cleanly" | prints success for "another instance holds the lock" or "nothing to do" | read what the wrapper's success branch actually covers |
| stale-looking log | output is block-buffered, not absent | `python -u`, `flush=True`, or `stdbuf` |

When two surfaces disagree, believe the one closest to the work — committed output
records — over the one closest to the supervisor. Then say plainly which surface is wrong
and why, so the person stops trusting it. Leaving a known-bad status script unflagged
means they will misread it again next week.

Full catalogue with commands: `references/status-surfaces.md`.

## Step 4 — Restarting and resuming

Read `references/restart-ordering.md` before starting anything. The short version:

- **Check the checkpoint first.** Was the last unit committed whole? A truncated trailing
  JSON line will crash the resume, and it is far cheaper to trim it now than to discover
  it after a five-minute model load.
- **Resume, don't restart.** Find the resume path before issuing any start command;
  restarting from zero on a multi-day run is an expensive, silent, irreversible mistake.
- **Start the dependency chain bottom-up, gated on readiness probes, not sleeps.** A
  model server, database or queue must answer a health check before the worker starts.
  Workers that refuse to start without their upstream are behaving correctly — that
  refusal is usually the whole "it's broken" report.
- **Never risk a second copy.** Check the lock and the process table before starting.
- **Reboot survival is a separate question from `enable`.** For user units,
  `systemctl --user enable` starts the job at *login*, not at boot; `loginctl
  enable-linger <user>` is the missing piece. It needs sudo — hand that command to the
  person rather than trying to run it.

## Step 5 — Then verify, then watch

After any start, close the loop with step 2 before reporting success. "The unit is
active" is not the deliverable; "the counter moved from 1530 to 1531" is.

For sustained watching, set a check interval matched to the work rate — not to your
impatience — and alert on conditions that mean something: unit inactive, dependency
unreachable, restart count increased, or two consecutive zero deltas. Report the delta on
every check, so a quiet report still carries evidence.

## Reporting

State the measurement, not a mood. Keep it to the shape below so it stays scannable:

```
Verdict:     progressing
Metric:      records_total in run/progress.json (written on commit)
Delta:       1531 → 1538  (+7)  over 14m22s  →  ~29/h
Position:    1538 / 5000 (31%) · ETA ~119h at current rate
Surfaces:    systemd MainPID 23940, 0 restarts · lock held by 23940 · log 58s old
Disagreement: ./status_import.sh says "stopped" — it reads run/import.pid, which systemd
              never writes. The counts it prints are still correct; the state line is not.
```

If you could not establish a delta, say that instead of hedging with liveness. "Alive,
progress not yet confirmed — re-checking in N minutes" is a complete and useful answer.

## Resource contention

When a second job is proposed while a long run is in flight — fine-tuning during
generation, a rebuild during an import — the question is arithmetic on the scarce
resource, not a yes/no about the new job. See `references/resource-contention.md` for
the VRAM/RAM/disk walkthrough and for how to check what installing new dependencies
would do to the environment the running job depends on.
