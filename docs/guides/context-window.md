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

No model is given more than it was trained for.

!!! note "Applies to the Tandem engine"
    The windows are written into the launch profiles, which Hermes reads only when the Tandem engine is configured. With Hermes's own llama.cpp engine, Hermes decides each model's settings itself, and `kit profiles` changes nothing.

On the 20 GiB test GPU that gives:

| Model | Window | Why |
|---|---|---|
| Qwen4 35B-A3B | 272K | Its experts sit in RAM, leaving most of the GPU for the cache |
| Qwen3.8 27B | 65K | A dense model that nearly fills the GPU by itself |

The second number is a real limit, not caution. Forced to 128K, Qwen3.8 27B still loaded but wrote 10 tokens a second instead of 18, because more of the model had to move off the GPU to make room.

!!! warning "An estimate on other hardware"
    The automatic rule is calibrated on those two measurements from one machine. On other hardware the installer labels its choice as an estimate.

## See the current windows

```bash
kit profiles
```

This rewrites the launch profiles and prints each model's window, and whether it was measured or estimated.

## Change it

```bash
kit profiles --context 131072                     # every model
kit profiles --model <model-id> --context 131072  # one model
kit profiles --context auto                       # back to automatic
coworker gateway restart --detach                 # load the new settings
```

A window you set is remembered: `kit profiles`, `kit refresh` and adding a model keep it. You can also choose a fixed size at the installer's context-window question, or with `"context_window": 131072` in an [answers file](../reference/answers-file.md).

!!! danger "Do not edit `presets.ini`"
    Hermes rewrites `runtimes/llamacpp/presets.ini` from the launch profiles every time it starts, so a change made there is lost. Change the window with `kit profiles`.

## If a model stops loading or slows down

The window's cache did not fit beside the model. Go back with `kit profiles --context auto` (or `--model ID --context auto`) and restart the background process.

## When a window is not enough

Hermes summarises older parts of a long conversation when the window fills. The optional [`hermes-lcm` plugin](plugins.md) replaces that with a store the agent can search and expand, so detail from early in a long chat can be recovered. It is experimental here.
