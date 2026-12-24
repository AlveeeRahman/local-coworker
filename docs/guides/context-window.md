# Context window

The context window is how much a model keeps in view at once: the conversation so far, the files it has read, and the results of the tools it has used. A larger window lets the agent work longer before it has to summarise and forget detail. It also costs GPU memory, and if it does not fit, the model slows down or does not load.

## How the size is chosen

Every token in the window takes cache memory on the GPU, and how much depends on the model. The installer reads each model's header, works out what one token costs, and picks the largest of these that fits beside the model:

| Size | Tokens |
|---|---|
| 272K | 272,000 |
| 200K | 200,000 |
| 128K | 131,072 |
| 65K | 65,536 |
| 32K | 32,768 |

No model is given more than it was trained for. 272K is the suggestion for agent work: long tasks and swarms fill a small window quickly.

## Several agents at once

In normal use Local Coworker opens as many places as fit the GPU, **each with the whole window**: usually two for the worker model and one for a large main model.

A swarm of more workers than that gets a window for each, smaller the more there are: four workers with 131,072 tokens each instead of two with 262,144, for example. The sizes come from the [table for your machine](models.md#a-swarm-how-much-context-each-worker-gets), and the usual windows are back when the swarm is done. While it runs, the health check may call the worker's window small.

Without this setting the engine opens four places over *one* window. The workers then push each other out, each is told its context is full, and compacting does not help, because the space is used by the others. `local-coworker doctor` reports an install in that state as "one window shared by all agents".

!!! note "Applies to the Tandem engine"
    The windows are written into the launch profiles, which Hermes reads only when the Tandem engine is configured. With Hermes's own llama.cpp engine, Hermes decides each model's settings itself, and `local-coworker profiles` changes nothing.

On the 20 GiB test GPU that gives:

| Model | Window | Why |
|---|---|---|
| Qwen4 35B-A3B | 272K for each of 2 conversations | Its experts sit in RAM, leaving most of the GPU for the cache |
| Qwen3.8 27B | 262K, the most it was trained for | A dense model that nearly fills the GPU: part of it runs on the CPU at this window |

A larger window costs a dense model speed. Qwen3.8 27B writes about 14 tokens a second at 262K and 19 at 128K. If speed matters more to you than long conversations, choose a smaller window.

!!! warning "An estimate on other hardware"
    The automatic rule is calibrated on those two measurements from one machine. On other hardware the installer labels its choice as an estimate.

## Test it on your machine

```bash
local-coworker doctor --models                    # every installed model
local-coworker doctor --models <model-id> --full  # one model, and fill all its windows at once
local-coworker doctor --models --fix              # set what does not fit to what does
```

In the chat the same test is `/doctor models`. It starts each model exactly as Hermes would, at its window, and checks that it fits, calls tools, reads pictures and keeps parallel conversations apart. It warns when less than 1 GiB of graphics memory is left while they run. That takes one to five minutes for each model. The result replaces the estimate. The installer offers this test at the end.

## See the current windows

```bash
local-coworker profiles
```

This rewrites the launch profiles and prints each model's window, and whether it was measured or estimated.

## Change it

```bash
local-coworker profiles --context 131072                     # every model
local-coworker profiles --model <model-id> --context 131072  # one model
local-coworker profiles --context auto                       # back to automatic
local-coworker gateway restart --detach                 # load the new settings
```

A window you set is remembered: `local-coworker profiles`, `local-coworker refresh` and adding a model keep it. You can also choose a fixed size at the installer's context-window question, or with `"context_window": 131072` in an [answers file](../reference/answers-file.md).

!!! danger "Do not edit `presets.ini`"
    Hermes rewrites `runtimes/llamacpp/presets.ini` from the launch profiles every time it starts, so a change made there is lost. Change the window with `local-coworker profiles`.

## If a model stops loading or slows down

The window's cache did not fit beside the model. `local-coworker doctor --models <model-id> --fix` finds one that does. Or go back with `local-coworker profiles --context auto` (or `--model ID --context auto`) and restart the background process.

## When a window is not enough

Hermes summarises older parts of a long conversation when the window fills. `/compact` does it at any time, and `/context` shows how full the window is. Before each compaction the chat is [saved to your vault](project-memory.md#chats-are-saved-by-themselves), and the record is given back to the model afterwards. A conversation that cannot be shortened any further is kept and you are told; Hermes would otherwise empty it.
