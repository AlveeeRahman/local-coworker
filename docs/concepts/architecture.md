# How it fits together

local-coworker installs other people's programs and joins them. This page shows the parts, how a request moves through them, and what this project changes.

## The parts

```mermaid
flowchart LR
    you(["You"]) -->|"typing or voice"| hermes["Hermes Agent<br/>chat, tools, skills, plugins"]
    hermes --> engine["Model engine<br/>Tandem or llama.cpp"]
    engine --> gpu[("Local models<br/>GPU and RAM")]
    hermes -.->|"optional, your key"| cloud[("Cloud model")]
    hermes -->|MCP| pw["Playwright MCP<br/>hidden browser"]
    hermes -->|MCP| dd["DeskDive<br/>your desktop"]
    hermes --> brain["Project Brain"]
    brain --> vault[("ObsidianVault<br/>Markdown notes")]
    hermes --> voice["Speech in and out<br/>on the CPU"]
```

The `kit` command sits beside all of this: it installs, checks, updates and removes the parts, and runs only when you call it.

| Part | Runs as | Where |
|---|---|---|
| Hermes Agent | Your terminal session, plus a background process (the gateway) that runs the model server and tools | `hermes-agent/` |
| Model engine | A server process Hermes starts and stops, loading one model at a time | `engine/` (Tandem), or Hermes's own |
| Playwright MCP, DeskDive | Processes Hermes starts and talks to over MCP (the Model Context Protocol) | `tools/` |
| Speech, voice typing | Commands Hermes runs for each reply or recording, each in its own Python environment | `tools/`, `models/speech/` |
| Project Brain | A Hermes plugin, called before each model call | `plugins/project-brain/` |
| `kit` | Runs only when you call it. Nothing runs in the background on its behalf | `~/.local/share/local-coworker` |

## A request, step by step

1. You type, or say, a message in `coworker`.
2. Project Brain searches the current project's notes and adds the best few excerpts.
3. Hermes sends the conversation to the default model. The gateway starts the engine with that model's launch profile if it is not already loaded.
4. The model answers, or asks for a tool: read a file, run a command, open a page (Playwright), click on the desktop (DeskDive), load a skill.
5. Hermes runs the tool, asking you first for a command its approval rules judge dangerous, and gives the result back to the model. This repeats until the model has an answer.
6. The answer is shown, and spoken if spoken replies are on.

With more than one model installed, the default model can hand tasks to a worker model in parallel (see [Roles](../guides/models.md#roles-which-model-does-what)).

## What this project adds

local-coworker's own code is the installer and these joins:

| Addition | What it is |
|---|---|
| The `kit` command and installer | Python standard library only, so it runs before anything is installed |
| The Hermes patch | Three small changes, below |
| Tandem.cpp patches | A copy fallback for CUDA 12, and a guard in the expert cache |
| DeskDive patches | Steering from its on-screen bar, a clean end to a session, an action that returns its screenshot. See [How browser and desktop work together](../desktop-and-browser.md#what-was-changed-in-deskdive-and-why) |
| Project Brain | A plugin and skill for per-project memory |
| `desktop-control` | A plugin and skill that keep the browser and desktop tools in their lanes |
| `engineering-loop`, `agent-reach` | Two skills |
| Launch profiles | Per-model engine settings measured or estimated for your hardware |
| The skill map | One role per skill, written into `SOUL.md` |

## The Hermes patch

Hermes starts only its own packaged engine, and decides every model's launch settings in code. The patch adds three things:

- **`local_runtime.engine_binary`** in `config.yaml`: run a locally built engine instead.
- **`runtimes/llamacpp/launch-profiles.json`**: each model's launch settings as data: its context window, engine options and image projector. The kit writes this file. A profile applies only while the engine it was measured on is configured.
- **`/effort`** as a second name for `/reasoning`.

Hermes is pinned to a tested commit. Its own `hermes update` would move past that commit; `kit repin` moves it back and applies the patch again. `kit doctor` says when Hermes is not on the pinned commit.

## Launch profiles

A launch profile says how to start the engine for one model on one machine: how much of the model goes on the GPU, the size of the expert cache, the context window, the projector. Settings measured on real hardware ship in `profiles/` in the repository, one file per hardware. A file applies only on a machine whose GPU name, VRAM, RAM (rounded to 8 GiB), CUDA version and engine build all match; anywhere else the kit writes estimated settings and marks them as estimates. Hermes regenerates its `presets.ini` from the profiles every time it starts.

## The install folder

Everything lives in one folder. [Files and folders](../reference/files-and-folders.md) lists what is in it and what is yours.
