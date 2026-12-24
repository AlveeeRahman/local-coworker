# How it fits together

local-coworker installs other people's programs and joins them. This page shows the parts, how a request moves through them, and what this project changes.

## The parts

```mermaid
flowchart LR
    you(["You"]) -->|"typing or voice"| hermes["Hermes Agent<br/>chat, tools, skills, plugins"]
    hermes --> engine["Model engine<br/>Tandem or llama.cpp"]
    engine --> gpu[("Local models<br/>GPU and RAM")]
    hermes -.->|"optional, your key"| cloud[("Cloud model")]
    hermes -->|MCP| pw["Playwright MCP<br/>its own browser"]
    hermes -->|MCP| dd["DeskDive<br/>your desktop"]
    hermes --> brain["Project Brain"]
    brain --> vault[("ObsidianVault<br/>Markdown notes")]
    hermes --> voice["Speech in and out<br/>on the CPU"]
```

The `local-coworker` command sits beside all of this: it opens the chat, installs, checks, updates and removes the parts, and runs only when you call it.

| Part | Runs as | Where |
|---|---|---|
| Hermes Agent | Your terminal session, plus a background process (the gateway) that runs the model server and tools | `hermes-agent/` |
| Model engine | A server process Hermes starts and stops, loading one model at a time | `engine/` (Tandem), or Hermes's own |
| Playwright MCP, DeskDive | Processes Hermes starts and talks to over MCP (the Model Context Protocol) | `tools/` |
| Speech, voice typing | Commands Hermes runs for each reply or recording, each in its own Python environment | `tools/`, `models/speech/` |
| Project Brain | A Hermes plugin, called before each model call | `plugins/project-brain/` |
| `local-coworker` | Runs only when you call it. Nothing runs in the background on its behalf | `~/.local/share/local-coworker` |

## A request, step by step

1. You type, or say, a message in `local-coworker`.
2. Project Brain searches the current project's notes and adds the best few excerpts. After the answer it saves the chat.
3. Hermes sends the conversation to the default model. The gateway starts the engine with that model's launch profile if it is not already loaded.
4. The model answers, or asks for a tool: read a file, run a command, open a page (Playwright), click on the desktop (DeskDive), load a skill.
5. Hermes runs the tool, asking you first for a command its approval rules judge dangerous, and gives the result back to the model. This repeats until the model has an answer.
6. The answer is shown, and spoken if spoken replies are on.

With more than one model installed, the default model can hand tasks to a worker model in parallel (see [Roles](../guides/models.md#roles-which-model-does-what)).

## What this project adds

local-coworker's own code is the installer and these joins:

| Addition | What it is |
|---|---|
| The `local-coworker` command and installer | Python standard library only, so it runs before anything is installed |
| The Hermes patches | Two, below |
| Tandem.cpp patches | A guard in the expert cache, and support for ternary models on the GPU |
| DeskDive patches | Steering from its on-screen bar, a clean end to a session, an action that returns its screenshot. See [How browser and desktop work together](../desktop-and-browser.md#what-was-changed-in-deskdive-and-why) |
| Project Brain | A plugin and skill for per-project memory |
| `playwright`, `deskdive` | Two skills that keep the browser and desktop tools in their lanes, and the `desktop-control` plugin behind the second |
| `local-coworker` | A plugin with `/read` and `/doctor` |
| `engineering-loop`, `agent-reach` | Two skills |
| Launch profiles | Per-model engine settings measured or estimated for your hardware |
| The skill map | One role per skill, written into `SOUL.md` |

## The Hermes patches

Hermes starts only its own packaged engine, and decides every model's launch settings in code. The first patch adds three things:

- **`local_runtime.engine_binary`** in `config.yaml`: run a locally built engine instead.
- **`runtimes/llamacpp/launch-profiles.json`**: each model's launch settings as data: its context window, engine options and image projector. Local Coworker writes this file. A profile applies only while the engine it was measured on is configured.
- **`/effort`** as a second name for `/reasoning`.

The second patch came with 1.5:

- **A context window for each conversation.** A profile's `slots` opens that many places, each with the full window. Hermes otherwise leaves the engine at four places over one shared window. A dense model with several places reads prompts in batches of 512: Hermes's own 2,048 left a 9B with two windows almost no graphics memory, and in long work the engine then answered "Compute error" to everything. For the same reason Tandem's pool of extra working buffers is off (`LLAMA_GRAPH_POOL=0`): each is as large as the longest conversation, and they gain about 1% speed.
- **`compression.on_exhausted: keep`**: a conversation that cannot be shortened any further is kept and reported, not emptied.
- **Tools by model.** A model whose template or test says it cannot call tools is offered none, and commands that need tools or images are left out of the `/` list.
- **`display.slash_menu`**: what a bare `/` lists. `@` lists the files and folders of the working folder.
- **Workers get your own words.** The main model writes each worker's task, and it can misread you: "the code in parts.txt" becomes "which programming language". Hermes adds your request, as you typed it, in front of every worker's task. It is sent only to a model on this machine or to the service that already has it.
- **Empty searches count as a loop.** Hermes notices a call that is repeated or fails. A worker that tries one new pattern after another, each finding nothing, passed unnoticed. After three such searches among six calls it is told to read the material itself, which part of a long file it has not read yet, and to say how it understood the request. `tool_loop_guardrails.warnings_enabled` turns this off with Hermes's other warnings.
- **A swarm gets the context its machine has.** When several workers start, Hermes looks up their number in `runtimes/llamacpp/swarm-table.json`, starts the worker model with that many places, and takes the next fallback when memory is short. Afterwards the model's usual settings come back. See [A swarm](../guides/models.md#a-swarm-how-much-context-each-worker-gets).
- **A copy of the project for each worker.** `delegation.worktree_isolation: swarm` gives every worker of a swarm in a git project its own copy and brings the changes back at the end.
- **Only saved skills are used.** With `skills.saved_only`, a skill without an entry in `skill-register.json` is neither listed nor loaded. A new one is shown in full, and gets its entry when you answer Y. See [Your own skills](../guides/skills.md#your-own-skills).
- **Ternary models.** Three tensor types in the GGUF reader, which Loyal 6GB needs.
- **Commands can be turned off.** `slash_commands.disabled` lists chat commands that are neither shown nor run.
- **Hermes does not update itself.** Its updater refuses in an install made by Local Coworker.
- **A model without tools says so.** When a model gets no tools, the chat names the model, the reason and the command that turns them back on.
- **Hermes starts after its plugins.** Hermes loaded its plugins and its background process at the same time, and each could end up waiting for the other. The first message then failed after a minute with "Gateway starting: deadline".

Hermes is pinned to a tested commit, and moves only with a Local Coworker release: see [How Hermes is updated](../about/hermes-updates.md). `local-coworker doctor` says when it is not on the pinned commit, and `local-coworker restore-hermes` puts it back and applies the patches again.

## Launch profiles

A launch profile says how to start the engine for one model on one machine: how much of the model goes on the GPU, the size of the expert cache, the context window, the projector. Settings measured on real hardware ship in `config/hardware/` in the repository, one file per hardware. A file applies only on a machine whose GPU name, VRAM, RAM (rounded to 8 GiB), CUDA version and engine build all match; anywhere else Local Coworker writes estimated settings and marks them as estimates. Hermes regenerates its `presets.ini` from the profiles every time it starts.

## The install folder

Everything lives in one folder. [Files and folders](../reference/files-and-folders.md) lists what is in it and what is yours.
