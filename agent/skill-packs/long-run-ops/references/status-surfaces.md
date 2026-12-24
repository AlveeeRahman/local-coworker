# Status surfaces and how each one lies

Read this when a status readout disagrees with what you expect, or before quoting any
single surface as proof that a job is working. `scripts/truth_check.py` automates every
check below; this file explains what it is finding and why the lie happens.

## Contents

- [Ranking the surfaces](#ranking-the-surfaces)
- [1. Pidfile status scripts](#1-pidfile-status-scripts)
- [2. Empty journalctl](#2-empty-journalctl)
- [3. Leftover lockfiles](#3-leftover-lockfiles)
- [4. Wrapper scripts that print success for failure](#4-wrapper-scripts-that-print-success-for-failure)
- [5. Buffered output](#5-buffered-output)
- [6. Interleaved logs from two writers](#6-interleaved-logs-from-two-writers)
- [7. Restart counters](#7-restart-counters)
- [8. Active-but-shutting-down](#8-active-but-shutting-down)

## Ranking the surfaces

Trust them in this order, strongest first. When two disagree, the higher one wins.

1. Committed output records — the deliverable itself
2. A checkpoint file written after each unit completes
3. Completion lines in the job's own log
4. The supervisor's view — `systemctl`, PID, port, unit state
5. A hand-written status script

Almost every confusing incident is someone reading level 4 or 5 and reporting it as if it
were level 1.

## 1. Pidfile status scripts

**The lie:** `./status.sh` prints `stopped` for a perfectly healthy job.

**Why:** the script reads `run/<job>.pid`, which the job writes when *it* daemonises
itself. Under systemd with `Type=simple` nobody writes that file, so it is absent or
holds a PID from a previous era. The counts such a script prints are usually read from
the real checkpoint and are still correct — only the state line is wrong, which is what
makes it convincing.

```bash
systemctl --user show <unit> -p MainPID,ActiveState   # the real answer
cat run/<job>.pid                                     # what the script read
```

Say explicitly which line of the script's output is wrong. Otherwise the same person
reads it again next week and reaches the same false conclusion.

## 2. Empty journalctl

**The lie:** `journalctl --user -u <unit> -f` shows the `Started ...` line and then
nothing forever, so the job looks dead.

**Why:** the unit redirects the process's own stdout somewhere else:

```ini
StandardOutput=append:/path/to/logs/job.log
StandardError=append:/path/to/logs/job.log
```

With that set, only systemd's own lifecycle messages reach the journal. Everything the
job prints goes to the file.

```bash
systemctl --user show <unit> -p FragmentPath   # find the unit file
grep -E 'Standard(Output|Error)' <fragment>    # check BEFORE recommending journalctl
```

Note the useful half of this: because systemd's own messages *do* still reach the
journal, `journalctl` remains the right place to read the restart history even when it
shows none of the job's output.

## 3. Leftover lockfiles

**The lie:** `run/job.lock` exists after a crash, so the job looks wedged and people
delete it — sometimes while a healthy instance is still running.

**Why:** `flock(2)` locks are held on the open file descriptor and released by the kernel
the moment the process exits, however it exits. The *path* persists; the *lock* does not.
A lockfile lying around is normal and harmless.

Ask who holds it open, not whether it exists:

```bash
lsof run/job.lock 2>/dev/null           # if lsof is installed
# stdlib equivalent, what truth_check.py does:
for fd in /proc/[0-9]*/fd/*; do [ "$(readlink -f "$fd" 2>/dev/null)" = "$(readlink -f run/job.lock)" ] && echo "$fd"; done
```

No holder means the file is inert and the next start will reuse it. A holder that is not
the unit's `MainPID` means two instances are competing — resolve that before starting
anything else.

## 4. Wrapper scripts that print success for failure

**The lie:** `run_job.sh` prints `exited cleanly (targets reached or stopped)` and exits
0, when what actually happened is that another instance held the lock and this one gave
up immediately.

**Why:** the wrapper's success branch covers several outcomes and only names the happy
one. This is very common in hand-rolled supervisors.

Read the wrapper's exit paths before quoting its message. If you cannot, cross-check with
a progress delta — a wrapper cannot fake a counter it is not writing.

## 5. Buffered output

**The lie:** the log has not been touched in twenty minutes, so the job looks stalled.

**Why:** Python block-buffers stdout when it is not a TTY, and a redirect to a file is not
a TTY. Output appears in 4–8 KB bursts.

Confirm before blaming the job:

```bash
grep -n 'flush=True\|-u\b\|stdbuf' <entrypoint> <unit file>
```

If the job already uses `print(..., flush=True)` or `python -u`, buffering is ruled out
and log silence is real evidence. Fix it at the source (`python -u`) rather than guessing
each time.

## 6. Interleaved logs from two writers

**The lie:** the log contains contradictory lines — a resume banner immediately after a
shutdown notice, two different supervisors reporting, timestamps out of order.

**Why:** `StandardOutput=append:` does not give the unit exclusive ownership. If someone
also runs the job by hand, both processes append to the same file. The result reads like
one confused process rather than two competing ones.

Tell-tale: two distinct message prefixes, or lines whose timestamps interleave rather
than increase. Check for a second instance with `ps` and with the lockfile holder scan
above before trying to interpret the content.

## 7. Restart counters

`NRestarts` is the cheapest early warning available and almost nobody reads it.

```bash
systemctl --user show <unit> -p NRestarts,Result
journalctl --user -u <unit> --since "6 hours ago" | grep -i "scheduled restart"
```

A non-zero count with `Restart=always` and `RestartSec=60` means the unit has been
churning. Two patterns to distinguish:

- **The unit exits immediately each time.** Usually a second instance holds the lock, so
  every spawn dies on startup. Wasteful but not data-damaging.
- **The unit runs a while and then dies.** Look at the exit code. `137` is
  `128 + SIGKILL`, typically the OOM killer or an external `kill -9`; check
  `journalctl -k | grep -i oom-kill` and the job's peak RSS. `143` is `128 + SIGTERM`, a
  deliberate stop.

Either way, check the checkpoint for partial or duplicated work around each restart
boundary, and count the downtime: 200 restarts at `RestartSec=60` is 3.3 hours of the
run's wall clock spent doing nothing, which no ETA calculation will show you.

## 8. Active-but-shutting-down

**The lie:** `systemctl is-active` says `active` and `MainPID` is unchanged, but the job
is on its way out.

**Why:** a well-behaved job traps `SIGTERM` and finishes its current unit of work before
exiting. During that window — which can be minutes for a long work item — every liveness
signal still reads green while the progress counter is frozen for good.

The log will say so if you look:

```bash
tail logs/job.log | grep -iE "signal (15|term)|shutting down|finishing.*then exit"
```

This is the sharpest illustration of the whole skill: the only surface that reveals a
job is ending is the one closest to the work.
