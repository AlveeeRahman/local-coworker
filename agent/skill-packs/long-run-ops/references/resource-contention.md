# Running something else while a long job is in flight

Read this when a second workload is proposed mid-run — fine-tuning during generation, a
reindex during an import, a dependency install on a machine whose environment the running
job depends on. The answer is arithmetic on the scarce resource plus a check on what the
running job would lose, not a yes/no about the new workload in isolation.

## Contents

- [The framing](#the-framing)
- [1. Measure, do not assume](#1-measure-do-not-assume)
- [2. VRAM arithmetic](#2-vram-arithmetic)
- [3. Host RAM and disk](#3-host-ram-and-disk)
- [4. Dependency-install preflight](#4-dependency-install-preflight)
- [5. Present it as a scheduling choice](#5-present-it-as-a-scheduling-choice)

## The framing

Separate two questions that get conflated:

- **Can this machine do X at all?** A capability question, answered from specs.
- **Can it do X *right now*, while the long run holds the resources?** A scheduling
  question, answered from live measurements.

Answering only the first produces a confident yes that turns into an OOM ten minutes
later. Answer both, and name which one you are answering.

## 1. Measure, do not assume

Read the actual numbers before doing any arithmetic:

```bash
nvidia-smi --query-gpu=name,memory.total,memory.used,memory.free --format=csv
free -g
df -h .
python3 -c "import torch;print(torch.__version__, torch.cuda.is_available())"
```

If `nvidia-smi` is not on `PATH`, look for it before concluding there is no GPU — driver
installs sometimes land it outside the default path, and "no GPU detected" is an
expensive wrong answer.

Total VRAM is not the budget. **Free** VRAM is, and on a machine running an inference
server the gap between them is most of the card.

## 2. VRAM arithmetic

For a transformer, the resident footprint is roughly:

```
weights + activations + gradients + optimizer state + fragmentation headroom
```

Quantized weight sizes are the fixed floor and are easy to compute:

| Precision | Bytes/param | 8B | 14B | 32B | 70B |
|---|---|---|---|---|---|
| fp16/bf16 | 2 | 16 G | 28 G | 64 G | 140 G |
| int8 | 1 | 8 G | 14 G | 32 G | 70 G |
| NF4 / int4 | ~0.5 | 3.6 G | 6.3 G | 14.4 G | 31.5 G |

Two things people get wrong:

- **Memory-optimising libraries shrink the stack on top of the weights, not the
  weights.** A "60% VRAM reduction" applies to activations, gradients and optimizer
  state. NF4 weights are the same size either way.
- **Adapter training does not free the base model.** LoRA/QLoRA trains a small adapter,
  but the frozen base still has to be somewhere — resident in VRAM, or streamed from host
  RAM or NVMe at a throughput cost.

Then subtract what is already resident. A 30B inference server holding 16 GB of a 20 GB
card leaves ~3.5 GB free, which is not a fine-tuning budget for anything. That is a
scheduling conflict, not a limitation of the training library.

## 3. Host RAM and disk

Layer-streaming approaches move the ceiling from VRAM to host RAM, and fall back to NVMe
when RAM will not hold the base. When that is the plan, check three things:

- **Available RAM, not total.** Page cache is reclaimable; a resident inference server is
  not.
- **Storage class.** Streaming from a spinning disk or SATA SSD is slow enough to be
  useless; NVMe is the assumption these designs are built on.
- **Page-locking.** On a busy machine, pinning can fail and silently fall back to pageable
  memory, which is much slower. Expect a warning in the log rather than an error.

## 4. Dependency-install preflight

**Installing into the environment a running job uses can break that job.** This is the
most common way a long run dies from an unrelated action, and pip will do it without
asking. It matters even when the new package is only being evaluated.

Before any install, check what would move:

```bash
# What is installed now, in the env the running job uses?
<env>/bin/pip list 2>/dev/null | grep -iE 'transformers|torch|peft|trl|bitsandbytes|numpy'

# What would the install actually do? --dry-run resolves without changing anything.
<env>/bin/pip install --dry-run '<package>[extras]' 2>&1 | tail -30
```

Read the dry-run for the words `Would install` next to a package the running job imports.
A pin like `transformers>=4.36,<5.0` against an installed `5.5.4` means a **downgrade**,
and every process that imported that library keeps running on the old code until it
restarts — so the breakage surfaces at the next restart, hours later, disconnected from
the cause.

The fix is almost always a separate environment rather than a version negotiation:

```bash
python3.12 -m venv ~/envs/<new-thing>
~/envs/<new-thing>/bin/pip install '<package>[extras]'
```

Check the interpreter version against the package's `requires-python` first — an
unsupported Python is a cleaner failure to catch now than after the venv exists.

## 5. Present it as a scheduling choice

When the resources genuinely conflict, the useful answer names the trade in the person's
own units, and leaves the decision with them:

> Feasible on this hardware, but not concurrently. The inference server holds 20 of
> 24 GiB and will for the remaining ~100 h of the run. Options: pause generation for
> the ~2 h of training, cap the server's context to free VRAM, or wait for the run to
> finish. Generation resumes from its checkpoint either way, so pausing costs only the
> wall-clock time, not progress.

"Costs only wall-clock, not progress" is the load-bearing detail, and it comes straight
from having verified the checkpoint. Say it explicitly — otherwise people avoid pausing a
long run out of a fear of losing it.
