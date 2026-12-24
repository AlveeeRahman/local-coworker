# Glossary

Add-ons
:   Four workflow helpers installed together: Ponytail, Superpowers, Humanizer and Caveman, plus Hermes's `advanced-delegation` and `obsidian` plugins.

Answers file
:   A JSON or TOML file that answers the installer's questions, for an install without a person at the keyboard. See [Answers file](answers-file.md).

Context window
:   How many tokens a model keeps in view at once. See [Context window](../guides/context-window.md).

Dense model
:   A model that uses all its weights for every token. The opposite of a mixture-of-experts model.

DeskDive
:   The desktop-control program the agent drives: mouse, keyboard, windows and screenshots. By lymvista.

Effort, reasoning level
:   How long a model thinks before it answers or acts: `none`, `minimal`, `low`, `medium`, `high`, `xhigh`. Set with `local-coworker default --effort` or `/effort` in the chat.

Engine
:   The program that runs a model: Tandem.cpp, or Hermes's own llama.cpp. See [Engines and speed](../concepts/engines.md).

Gateway
:   Hermes's background process. It runs the model server and the tools. Restart it with `local-coworker gateway restart --detach`.

GGUF
:   The file format of the models the engines run. Its header says what kind of model it is, which Local Coworker reads before downloading.

Hermes Agent
:   The open-source AI agent by Nous Research that local-coworker installs.

Launch profile
:   One model's engine settings for one machine: what goes on the GPU, the cache, the context window. Written to `runtimes/llamacpp/launch-profiles.json`.

MCP
:   The Model Context Protocol, through which Hermes talks to the browser and desktop tools.

Main model
:   The model you talk to. Also called the default model.

Mixture of experts (MoE)
:   A model with many expert blocks that uses only a few for each token. Qwen4 35B-A3B has 35 billion parameters and about 3 billion active per token. Tandem keeps the experts in RAM and the busiest on the GPU.

Pin
:   A fixed version: a full commit hash, a hash-locked package, or a file's SHA-256. Everything Local Coworker downloads is pinned, in `config/versions.json` and `requirements/`.

Playwright MCP
:   Microsoft's browser tool. It drives a browser of its own and gives the model each page as text.

Project Brain
:   local-coworker's per-project memory: Markdown notes recalled at the start of each turn.

Projector
:   The part of a vision model that turns an image into something the model reads. About 1 GB per model.

Quantisation
:   A smaller version of a model's weights, such as `Q4_K_M` or `IQ4_XS`. Smaller files fit more easily and lose some quality.

Skill
:   Instructions, and sometimes scripts, that the agent loads when a job calls for it. See [Skills](../guides/skills.md).

Skill pack
:   A group of skills fetched from one repository at a pinned commit.

Skill map
:   The "Which skill for which job" section Local Coworker writes into `SOUL.md`, giving each installed skill one role.

`SOUL.md`
:   The agent's standing instructions, read at the start of each chat. Yours to edit, apart from the skill map section.

Tandem.cpp
:   A fork of llama.cpp, by ewhacc, that runs mixture-of-experts models larger than the GPU. Built on your machine.

Test host
:   The one workstation everything was measured on: Ryzen 9 9950X, 60 GiB RAM, RTX 4000 Ada 20 GiB, Ubuntu 24.04, X11.

Worker
:   A smaller model the default model can hand tasks to in parallel.
