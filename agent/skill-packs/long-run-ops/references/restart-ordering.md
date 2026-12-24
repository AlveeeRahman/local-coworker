# Restarting and resuming a long run

Read this before issuing any start command. The expensive mistakes here are silent:
restarting from zero, running two instances at once, or resuming onto a truncated
checkpoint. All three are cheaper to prevent than to detect.

## Contents

- [Order of operations](#order-of-operations)
- [1. Verify the checkpoint before starting](#1-verify-the-checkpoint-before-starting)
- [2. Resume, do not restart](#2-resume-do-not-restart)
- [3. Start the dependency chain bottom-up](#3-start-the-dependency-chain-bottom-up)
- [4. Readiness probes, not sleeps](#4-readiness-probes-not-sleeps)
- [5. Guard against a second instance](#5-guard-against-a-second-instance)
- [6. Reboot survival](#6-reboot-survival)
- [7. Close the loop](#7-close-the-loop)

## Order of operations

1. Verify the checkpoint
2. Find the resume path
3. Start dependencies, gated on health
4. Start the worker
5. Confirm a progress delta

Skipping straight to 4 is what produces "I started it, is it working? I don't know."

## 1. Verify the checkpoint before starting

A job killed mid-write can leave a partial trailing record that crashes the resume — and
you will discover it only after a multi-minute model or index load. Check first; it costs
a second.

```bash
tail -c 2000 out/records.jsonl | tail -3        # eyeball the last records
python3 -c "
import json,sys
bad=0
for i,l in enumerate(open('out/records.jsonl'),1):
    try: json.loads(l)
    except Exception as e: bad+=1; print('line',i,e)
print('bad lines:',bad)"
```

Also confirm the checkpoint and the output agree. If `state/progress.json` says 1200 and
`wc -l out/records.jsonl` says 1196, one of them is stale — resuming from the larger
number silently drops four records, resuming from the smaller may duplicate them.

If a record is truncated, trim exactly that line and note the count. Never truncate more
than you can name.

## 2. Resume, do not restart

Find the resume path *before* issuing any start command. Most long jobs resume by default
from a checkpoint, but a wrapper flag such as `--fresh`, `--reset` or a wiped state
directory will restart from zero, and on a multi-day run that is unrecoverable.

Read the entrypoint's argument handling and the unit's `ExecStart` line, then predict the
line the job will print on startup — something like `resume: 1200 records, 90 images`.
After starting, check that it printed the number you predicted. A resume banner showing
`0` is the moment to stop, not the moment to move on.

## 3. Start the dependency chain bottom-up

Enumerate what the worker needs: a model server, a database, a queue, a mounted volume.
Start each one and confirm it is *ready* before starting the next.

A worker that refuses to start because its upstream is missing is behaving correctly, and
that refusal is very often the entire "it stopped working" report. The fix is ordering,
not the worker.

Watch for the reverse hazard too: a worker that does *not* refuse. Some workers block and
retry forever on a dead upstream, staying resident and producing nothing — the exact case
where every liveness signal reads green and output is zero.

## 4. Readiness probes, not sleeps

`sleep 30` is wrong in both directions: too short on a cold cache, wasted time on a warm
one. Poll for the condition instead, with a bounded timeout.

```bash
for i in $(seq 1 120); do
  curl -sf --max-time 2 http://127.0.0.1:8080/health >/dev/null && { echo ready; break; }
  sleep 2
done
```

Model servers are the common case, and their load time varies wildly with page cache — a
13 GB model can take four minutes cold and four seconds warm. Poll; do not guess.

In systemd, express the dependency in the unit rather than in a script:

```ini
After=model-server.service
Requires=model-server.service
```

`After=` alone orders startup but will not restart the worker if the dependency is
missing; `Requires=` couples them. Neither replaces the health check — systemd considers
a `Type=simple` service "started" the instant it forks, long before it is ready.

## 5. Guard against a second instance

Before starting anything, ask whether an instance is already running:

```bash
systemctl --user show <unit> -p ActiveState,MainPID
ps -eo pid,ppid,etime,args | grep -F '<entrypoint>' | grep -v grep
```

plus the lockfile holder scan in `status-surfaces.md`. A manually-started copy plus an
enabled unit is a recurring, hard-to-read failure: both append to the same log, one spins
on the lock and dies every `RestartSec`, and the restart counter climbs into the hundreds
while output looks normal.

If you find both, stop the manual one and let the supervised one own the work — but only
after confirming which of the two currently holds the lock, since that is the one doing
the work.

## 6. Reboot survival

`systemctl --user enable <unit>` is not enough. User units start at *login*, so a headless
reboot leaves them down until someone signs in. The missing piece:

```bash
sudo loginctl enable-linger $USER
```

That needs sudo, so hand the command to the person rather than trying to run it. Verify
afterwards with `loginctl show-user $USER -p Linger`.

For a job that must come back with no human present, a system unit with an explicit
`User=` is more predictable than a user unit plus linger. Either way, the only real test
is a reboot — `systemctl --user is-enabled` tells you nothing about boot behaviour.

## 7. Close the loop

Starting is not finishing. After any start, confirm a progress delta before reporting
success:

```bash
python3 scripts/progress_probe.py --file-lines out/records.jsonl \
    --total 5000 --interval 300 --unit-seconds 96
```

Report the delta, not the unit state. "Resumed at 1200 and the counter reached 1205 over
the next eight minutes" is a result; "the service is active" is a hope.
