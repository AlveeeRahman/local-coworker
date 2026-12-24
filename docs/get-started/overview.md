# What it is

local-coworker is an installer and a set of joins. It puts [Hermes Agent](https://github.com/NousResearch/hermes-agent), an open-source AI agent by Nous Research, on your Linux PC and sets it up as a private coworker that runs on your own hardware.

<span class="applies-to">Applies to release 1.5.0 · Linux x86_64</span>

## Why it exists

Getting a local agent to the point where it is useful takes a lot of separate work: building an engine that runs a large model on a consumer GPU, choosing models that fit, sizing their context windows, wiring up a browser, desktop control, memory and voice, and making all of that survive an update. That setup was done by hand on one workstation and took about a week. local-coworker reproduces it, so the next machine does not need the same week.

## What you get

| Part | What it does | Made by |
|---|---|---|
| **Agent** | Chat, tools, skills, plugins and the model router. You talk to it in a terminal with `local-coworker` | Hermes Agent v1.0.4, Nous Research, with two patches |
| **Engine** | Runs the models on your GPU. Tandem keeps a large model's experts in RAM and the busiest on the GPU, so a model bigger than the GPU still runs fast | [Tandem.cpp](https://github.com/ewhacc/tandem.cpp) v0.7.2 (a fork of llama.cpp), built on your machine; or Hermes's own llama.cpp |
| **Models** | Picked from a tested list for your GPU, or found through llmfit, Hugging Face's trending list or a link you paste | Their publishers; each file pinned by checksum |
| **Project memory** | Markdown notes per project, recalled at the start of each turn, saved when you ask | Project Brain, part of this project |
| **Browser** | Reads and works with web pages in a browser of its own | [Playwright MCP](https://github.com/microsoft/playwright-mcp), Microsoft |
| **Desktop control** | Moves the mouse, types and reads the screen, with a bar you can steer and stop | [DeskDive](https://github.com/lymvista/DeskDive) by lymvista, with four patches |
| **Spoken replies** | Reads the agent's answers aloud, on the CPU | Qwen3-TTS, Piper or KittenTTS |
| **Voice typing** | Turns what you say into the message, on the CPU | NVIDIA Nemotron, or Whisper |
| **Skills and add-ons** | Research, fact checking, writing, documents, security review, workflow habits | Their own authors, each at a pinned commit |
| **The `local-coworker` command** | Opens the chat, and adds, removes, checks, updates and uninstalls all of the above | This project |

Project memory, the add-ons, the skill packs and the browser are on by default; the rest is off until you choose it. Every part can be added or left out. The [installer walkthrough](installer-walkthrough.md) lists each choice and its default.

## What it is not

- **Not a fork of Hermes Agent.** It installs Hermes at a tested commit and applies two patches (see [How it fits together](../concepts/architecture.md#the-hermes-patches)). Hermes's own documentation applies to everything else.
- **Not a sandbox.** The agent runs commands and edits files with your user's access. Read the [security model](../concepts/security.md) before you give it keys or folders that matter.
- **Not a cloud service.** There is no account and nothing to sign in to. Local models, speech and voice typing run on your machine; Local Coworker itself collects nothing. Cloud models are optional and use your own keys. See [Network and privacy](../network-and-privacy.md).

## How it is installed

```mermaid
flowchart LR
    A["get.sh<br/>(one line in a terminal)"] --> B["Release archive<br/>checked against SHA-256<br/>and build provenance"]
    B --> C["Installer<br/>scans the machine,<br/>asks, shows the plan"]
    C --> D["Install folder<br/>~/coworker"]
    D --> E["local-coworker<br/>opens the chat"]
    D --> F["local-coworker add, remove,<br/>doctor, update, uninstall"]
```

Everything goes into one folder you choose (`~/coworker` by default), plus three commands in `~/.local/bin`. Nothing runs as root: when something needs `sudo`, the installer names the command and stops. [Files and folders](../reference/files-and-folders.md) lists everything that is written.

## Where it has been tested

On one workstation: Ryzen 9 9950X, 60 GiB RAM, NVIDIA RTX 4000 Ada with 20 GiB, Ubuntu 24.04 on X11. On every change, CI also installs it in bare Ubuntu 22.04, Ubuntu 24.04, Debian 12 and Fedora 43 containers and on a fresh virtual machine. Once a week, and when the engine changes, it builds the engine under CUDA 12.4, 12.8, 13.0 and 13.5. What has not been tested is listed plainly in [Reproducibility](../reproducibility.md) and the [README](https://github.com/AlveeeRahman/local-coworker#what-has-been-tested-and-what-has-not).

Next: [System requirements](requirements.md).
