<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.png">
    <img src="docs/assets/banner-light.png" alt="local-coworker banner: Ember, a small amber flame with a face sitting on a heatsink, beside the words: When your AI subscription fails you, local-coworker saves you. buildforpeople.dev/p/local-coworker" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/AlveeeRahman/local-coworker/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/AlveeeRahman/local-coworker?label=release&color=F2A33A&logo=github&logoColor=white&style=for-the-badge&labelColor=121A24"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/github/license/AlveeeRahman/local-coworker?color=1A8F82&style=for-the-badge&labelColor=121A24"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/AlveeeRahman/local-coworker"><img alt="OpenSSF Scorecard" src="https://img.shields.io/ossf-scorecard/github.com/AlveeeRahman/local-coworker?label=OpenSSF%20Scorecard&style=for-the-badge&labelColor=121A24"></a>
  <br>
  <a href="https://github.com/AlveeeRahman/local-coworker/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/AlveeeRahman/local-coworker/ci.yml?branch=main&label=CI&logo=githubactions&logoColor=white&style=for-the-badge&labelColor=121A24"></a>
  <a href="https://github.com/AlveeeRahman/local-coworker/actions/workflows/cuda-build.yml"><img alt="CUDA build" src="https://img.shields.io/github/actions/workflow/status/AlveeeRahman/local-coworker/cuda-build.yml?branch=main&label=CUDA%20build&logo=nvidia&logoColor=white&style=for-the-badge&labelColor=121A24"></a>
  <a href="https://github.com/AlveeeRahman/local-coworker/actions/workflows/codeql.yml"><img alt="CodeQL" src="https://img.shields.io/github/actions/workflow/status/AlveeeRahman/local-coworker/codeql.yml?branch=main&label=CodeQL&logo=github&logoColor=white&style=for-the-badge&labelColor=121A24"></a>
</p>

**Easy, plug-and-play local Hermes Agent.** It sets up [Hermes Agent](https://github.com/NousResearch/hermes-agent) with local models, project memory, a web browser, desktop control and voice. It reproduces a setup that was built and tested by hand on one workstation, so the next machine does not need the same week of work.

**Instructions made for small local models.** A model on your own graphics card reads its instructions again in every new chat, and a small one trips over contradictions. Local Coworker states each working rule once, gives a worker only what a worker can use, and lets the program step in when a model gets stuck: it points to the lines not read yet, to the right file, and ends endless loops. [What the model is told, and how it was measured](docs/concepts/prompt.md).

**Linux x86_64 only for now.** macOS and Windows are not supported yet, and testers are wanted: see [CONTRIBUTING.md](CONTRIBUTING.md).

This is an independent project. It is not made or endorsed by Nous Research; it installs their open-source agent and adds to it.

## Install

```bash
curl -fsSL https://github.com/AlveeeRahman/local-coworker/releases/latest/download/get.sh | bash
```

That script downloads the latest release, checks it against the SHA-256 written inside the script itself, unpacks it under `~/.local/share/local-coworker` and starts the installer. It never runs `sudo`. To read it before running it, or to check a release's build provenance yourself, see [docs/lifecycle.md](docs/lifecycle.md).

From source instead, for contributors:

```bash
git clone https://github.com/AlveeeRahman/local-coworker
cd local-coworker
./install.sh
```

The installer scans the machine, asks its questions on a full-screen terminal interface, shows the plan, and installs after you confirm. Pressing Enter at every question gives a working install on hardware that can run one of the tested models. It never runs `sudo`.

```bash
./install.sh --dry-run            # print every command and file, change nothing
./install.sh --yes                # ask nothing, take every default
./install.sh --answers my.json    # read the answers from a file (examples/answers.json)
./install.sh --models-from ~/models   # link model files you already have instead of downloading
./install.sh --ui plain           # numbered prompts; also: tui (default), dialog (whiptail), none
```

With the one-line install the same options go after `bash -s --`, for example `curl -fsSL .../get.sh | bash -s -- --dry-run`.

Everything goes into one folder (default `~/coworker`) plus three links in `~/.local/bin`: `local-coworker`, `hermes-loop` and `hermes-brain`. A link that already belongs to another install is left alone. The one-line installer keeps Local Coworker itself in `~/.local/share/local-coworker`. Three other things are written outside those folders: a one-line note of where the install is (`~/.config/local-coworker/root`), the download caches of `uv` and `npm`, and, if `~/.local/bin` is not on your `PATH`, one line that Hermes's installer adds to your shell's startup file.

**Needs:** Python 3.9+, `git` 2.25+, `curl` and `libatomic1`. An NVIDIA GPU with `cmake`, `gcc`, `g++`, `make` and the CUDA toolkit (`nvcc`) to build the Tandem engine; Rust 1.89+ for desktop control. The full list, with package names for Ubuntu, Debian and Fedora, is [docs/dependencies.md](docs/dependencies.md); `local-coworker dependencies` checks it against your machine, and the installer names everything that is missing before it changes anything.

## What it asks

| Step | Question | Default |
|---|---|---|
| Location | Install folder | `~/coworker` |
| Models | Local models, cloud models, or both | Local |
| | Engine: Tandem, or Hermes's own llama.cpp | Tandem, when it can be built |
| | Which tested models | The ones recommended for this machine |
| | Look for others | Only if nothing recommended fits |
| | Read images and screenshots | Yes |
| | Which model is the main one, and which small one does the work of a swarm | The fastest; the smallest |
| | Context window: automatic, 272K, 128K, 65K or 32K tokens | Automatic: the largest that fits, up to 272K |
| | Test each model at the end | Yes, when a person answers |
| Cloud keys | Anthropic, OpenAI, OpenRouter, Gemini, Hugging Face token | None |
| Tools | Memory, add-ons, skill packs, browser, screen control (DeskDive), document reader | On |
| | Raven, spoken replies, voice typing, trace log, start at login | Off |
| Voice | Which voice speaks, which model listens | Qwen3-TTS, Nemotron |
| Review | Install, change something, or cancel | |

**Engine.** Tandem keeps a large model's experts in RAM and caches the busiest on the GPU, so a model bigger than the GPU still runs fast. Hermes's own llama.cpp needs nothing built and is best when the model fits on the GPU.

**Context window.** How much a model keeps in view at once. Each token in the window takes GPU memory, and how much depends on the model: the installer reads each model's header, works out what one token costs, and picks the largest of 272K, 200K, 128K, 65K and 32K whose cache fits beside the model. Each conversation of a swarm gets that whole window, not a share of it. On the 20 GiB test host the default model (Qwen4 35B-A3B, whose experts sit on the CPU) gets 272K for each of two conversations, and a dense 27B model the 262K it was trained for, at 14 tokens a second instead of 19 at 128K. You can pick a fixed size at the question, or later with `local-coworker profiles --context 131072`, for one model with `--model ID`, or back to automatic with `--context auto`; restart the agent afterwards. On other hardware the automatic choice is an estimate until `local-coworker doctor --models` (in the chat: `/doctor models`) has started each model at its window and checked that it fits, calls tools and keeps parallel conversations apart.

**Finding other models.** Three ways: [llmfit](https://github.com/AlexsJones/llmfit) scores models for your hardware; Hugging Face's trending list, filtered to what fits; or a link you paste. A link can be a repository (`user/repo`), one file (`.../blob/main/model.gguf`), a folder (`.../tree/main/UD-IQ4_XS`) or `hf.co/user/repo:Q4_K_M`. Local Coworker reads the file's header over the network, without downloading it, to tell what kind of model it is before judging the fit.

**Keys** are written to `<install>/.env` with mode 600 and nowhere else.

## Afterwards

```bash
local-coworker                  # open the chat
local-coworker doctor                      # what works, what does not, and the command that fixes it
local-coworker doctor --live               # also loads the default model and asks it to answer
local-coworker default <id> --effort low   # the default model and how hard it thinks
local-coworker add model                   # from the catalogue, or: local-coworker add model hf.co/user/repo:Q4_K_M
local-coworker add voice                   # also: browser, desktop, listen, traces, addons, skills, key, engine, service
local-coworker add skills documents blender # only some skill packs; `local-coworker remove skills` takes them out again
local-coworker add listen --asr whisper-small    # a different recogniser; local-coworker add voice --tts piper
local-coworker remove model <id>           # also: browser, desktop, voice
local-coworker models catalog              # the tested models, judged for this machine
local-coworker models llmfit [coding]      # llmfit's picks for this hardware
local-coworker models suggest [words]      # trending Hugging Face models that fit
local-coworker models inspect <link>       # size, type and verdict for a link, before downloading
local-coworker list                        # what Local Coworker installed
local-coworker rollback                    # undo the last update
local-coworker restore-hermes              # put Hermes back on the tested version, patches applied again
local-coworker adopt --root <folder>       # take over an install that was set up by hand
local-coworker update                      # the newest release, Hermes included; undone by itself if a check fails
local-coworker report                      # a description of the install that is safe to paste into an issue
local-coworker uninstall                   # remove the program; your notes, keys and settings stay unless --purge
```

The full documentation, from the first install to every option of the command, is in [docs/](docs/index.md), and builds into a searchable site. How this project is held to reproducibility, given that an AI agent wrote most of it: [docs/reproducibility.md](docs/reproducibility.md). How the browser and desktop tools work together, and what was changed in DeskDive: [docs/desktop-and-browser.md](docs/desktop-and-browser.md). Something not working: [docs/troubleshooting.md](docs/troubleshooting.md). Updating and removing: [docs/lifecycle.md](docs/lifecycle.md). What contacts the network and what is collected (by Local Coworker: nothing): [docs/network-and-privacy.md](docs/network-and-privacy.md).

In the chat:

| Command | Does |
|---|---|
| `/model` | Switch between installed models. One model is loaded at a time on a single GPU |
| `/effort low` | How hard the model thinks: `none`, `low`, `medium`, `high`. Add `--global` to keep it. Same as Hermes's `/reasoning` |
| `/voice on` | Voice typing, when it is installed |
| `/goal <what done looks like>` | Keep working toward a goal for up to eight turns |

A browser or desktop request is an ordinary message: "find the opening hours of the city library", "open Files and go to Downloads". The agent picks the tool: web pages in a browser of its own (`/playwright`), your screen and your apps with DeskDive (`/deskdive`; `/computer-use` means the same). While the agent controls the desktop a bar appears at the top of the screen. Typing in the bar steers the task, moving the mouse or pressing a key takes control back, Stop ends it and removes the bar.

## What gets installed

| Part | What | Pinned by |
|---|---|---|
| Agent | Hermes Agent v1.0.4, with two patches (below) | commit, and a SHA-256 of its installer |
| Engine | [Tandem.cpp](https://github.com/ewhacc/tandem.cpp) v0.7.3, built locally; or Hermes's own llama.cpp | commit |
| Models | Your choice. Tested: Qwen4 35B-A3B, Qwen3.8 27B, GLM-5.3-Flash, Loyal 6GB, Muse Glimmer 1.5 30B, a 27B coder and a 9B worker | repository commit, size and SHA-256 per file |
| Memory | Project Brain: Markdown notes in an Obsidian-style vault, searched with SQLite FTS5. Every chat is saved there by itself; `/brain` picks up the last one | in this repository |
| Browser | Playwright MCP 0.0.87, driving a browser already on the machine, in a window you can watch (`/playwright`) | npm lock file with integrity hashes |
| Screen | [DeskDive](https://github.com/lymvista/DeskDive) 0.2.0, part of every install on a machine with a screen (`/deskdive`), with four patches, three of them reported upstream ([#95](https://github.com/lymvista/DeskDive/pull/95), [#102](https://github.com/lymvista/DeskDive/issues/102)) | commit |
| Document reader | [GLM-OCR](https://huggingface.co/zai-org/GLM-OCR) on the GPU: `/read FILE` | repository commit, size and SHA-256 per file |
| Raven | [Raven](https://github.com/EverMind-AI/Raven) 0.2.10, a second chat in front of Hermes: `local-coworker raven`. Off until you pick it | release file and packages by SHA-256 |
| Spoken replies | Qwen3-TTS 1.7B on the CPU (default), or Piper, or KittenTTS | hash-locked packages; weights by commit and SHA-256 |
| Voice typing | Nemotron streaming 0.6B on the CPU (default, English), or Whisper base to large-v3 turbo | hash-locked packages; model by commit and SHA-256 |
| Add-ons | Ponytail, Superpowers, Humanizer, Caveman; Hermes's `advanced-delegation` plugin, which gives the swarm its worker routes, and `obsidian` | commit |
| Skill packs | Twenty-eight skills in twelve packs (listed below) | commit; six are in this repository |
| Extra plugins | bubblewrap (sandbox) and hermes-security; each off until you pick it | commit |
| Model advice | [llmfit](https://github.com/AlexsJones/llmfit), only when you ask for suggestions | version (see SECURITY.md) |
| Trace log | NVIDIA NeMo Relay, built into Hermes, writing to a local file | configuration only |

`config/versions.json` and `requirements/` hold every pin. Patches live in `patches/` and each is applied once. [SECURITY.md](SECURITY.md) says what is verified and what is not.

The desktop-control patches ship with this project whatever happens upstream. When DeskDive releases a version that includes them, or changes the same code, the pin and the patches here are updated together and tested before they change.

### Skills and plugins this project adds

Five skills and three plugins are part of every install: the table has them all, two of the plugins beside the skill they belong to. Six more skills come as the pack `included` below. Nothing from anyone's personal setup is included.

| Name | Kind | What it does |
|---|---|---|
| `engineering-loop` | skill | Reproduce, change, verify, and leave evidence, without waiting for a prompt between steps |
| `project-brain` | skill and plugin | Per-project memory: recalls relevant notes at the start of a turn, saves each chat by itself and before every compaction, saves decisions on request; `/brain`, `/vault` or `/obsidian` in the chat |
| `local-coworker` | plugin | `/read` for PDFs and pictures, `/doctor` to check the install and test the models |
| `playwright` | skill | Web pages and web searches in the agent's own browser |
| `deskdive` | skill, with the plugin `desktop-control` | Your own screen, and how to act on it safely; the plugin keeps the desktop bar in step with the chat |
| `agent-reach` | skill | Web research on a budget: search, read at most five pages, verify, save a note. Adapted for Hermes from [Agent-Reach](https://github.com/Panniantong/Agent-Reach) (MIT) |

### Skill packs

Fetched at install time from their own repositories, each at a pinned commit, or copied from this one, and put in `skills/upstream/` with the licence and a note of where they came from. The installer asks which packs you want; all are on by default.

| Pack | Skills | For | From |
|---|---|---|---|
| `doublecheck` | `doublecheck` | Checking the claims in an answer or a draft, with a source for each. Needs web search | [github/awesome-copilot](https://github.com/github/awesome-copilot), MIT |
| `research-hound` | `research-hound` | Literature review, citation checks, scientific writing and evaluation | [AlveeeRahman/research-hound](https://github.com/AlveeeRahman/research-hound), MIT |
| `skill-vision` | `skill-vision` | Validating, testing and scoring agent skills | [AlveeeRahman/skill-vision](https://github.com/AlveeeRahman/skill-vision), MIT |
| `agent-oracle` | `agent-oracle` | Designing and debugging multi-agent and long-running agent systems | [AlveeeRahman/agent-oracle](https://github.com/AlveeeRahman/agent-oracle), MIT |
| `hermes-optional` | `llm-wiki`, `research-paper-writing`, `grill-me`, `ast-grep` | A markdown knowledge base, ML paper writing, a plan interview, structural code search | Hermes Agent's own optional skills, copied from the pinned checkout (nothing is fetched), MIT |
| `documents` | `docx`, `pptx`, `xlsx` | Creating and editing Word, PowerPoint and Excel files on this machine. Their `pdf` skill is left out because Hermes ships its own skill of that name | [anthropics/skills](https://github.com/anthropics/skills), Apache-2.0 |
| `builders` | `skill-creator`, `mcp-builder` | Writing skills; writing MCP servers, which give an agent new tools | [anthropics/skills](https://github.com/anthropics/skills), Apache-2.0 |
| `agent-engineering` | `agent-workflow-designer`, `skill-tester`, `mcp-server-builder` | Planning a workflow for several agents; testing a skill's scripts; an MCP server from an OpenAPI file | [alirezarezvani/claude-skills](https://github.com/alirezarezvani/claude-skills), MIT |
| `blender` | `blender-core`, `blender-character-rigging`, `blender-animation`, `blender-export-pipelines` | Working in Blender: scripting, rigging, animation, export to game engines and the web | [EL4CTEO/blender-skills](https://github.com/EL4CTEO/blender-skills), MIT |
| `threejs` | `threejs-animation` | Animated 3D on a web page | [iart-ai/webgl-animation-skills](https://github.com/iart-ai/webgl-animation-skills), MIT |
| `security-review` | `security-best-practices` | Reviewing Python, JavaScript or Go code for security, with rules for each framework. For a full audit with several reviewers there is the plugin `hermes-security` | [openai/skills](https://github.com/openai/skills), Apache-2.0 |
| `included` | `deep-research`, `hall-hunter`, `huggingface`, `local-pdf`, `long-run-ops`, `machine-learning` | A long report with several workers reading; checking a text for claims that are not true; models from the Hub; reading scans with OCR; long jobs; predicting from data | This repository, `agent/skill-packs/`. `huggingface` and `machine-learning` are put together from [huggingface/skills](https://github.com/huggingface/skills) and [K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills); each has a NOTICE |

Most of these skills were written for another program and get a short "Running on Hermes" note: which tools to use here, and to check for a program before relying on it. The installer adds none of those programs. `docx`, `pptx` and `xlsx` need LibreOffice, pandoc, poppler and a few Python and npm libraries for some jobs (`local-coworker dependencies` shows which programs are present), the `blender` skills need Blender 5.2 or newer, and `deep-research` and `agent-reach` search the web, which works without a key at a low limit (`local-coworker setup tools` sets up a provider of your own). `local-pdf` reads scans with the document reader from the table above. A skill of the same name that your install already has is left alone.

Left out on purpose: Hermes's optional `pr-lens` skill, because it runs an npm package at whatever version is newest when it is used, which nothing here could pin.

### Extra plugins

A plugin acts on every turn, so none is on unless you pick it at the "Extra plugins" question or with `local-coworker add plugins <name>`. `local-coworker remove plugins <name>` disables it, undoes its settings and deletes its files.

| Plugin | What it does | From | Know before you turn it on |
|---|---|---|---|
| `bubblewrap` | Runs every command the agent issues inside a sandbox: the system read-only, the working folder writable, your keys and the agent's own folder hidden | Hermes's official plugins, v1.5.5, MIT | Needs `bwrap` 0.9 and permission to create user namespaces, which Ubuntu 24.04 restricts by default. The installer tries a sandbox first and refuses to turn the plugin on if it does not start, because a sandbox that cannot start leaves the agent unable to run anything. No system-call filter; network is all or nothing |
| `hermes-security` | Reviews a repository for security bugs with several reviewers, keeps the evidence and exports a report | Hermes's official plugins, v0.1.6, Apache-2.0 | Up to ten reviewers at once is slow on one local model. Its dependency check sends package names to api.osv.dev; the installer turns that off |

### One role for each skill

Several of these skills cover neighbouring ground: some can tidy prose, some can plan, some can look things up. So that they do not compete, `config/skills.json` gives each one a job, and the installer writes the entries that are actually installed into the agent's `SOUL.md` as a short "Which skill for which job" section, in the order they should be tried. It is rewritten whenever a pack or plugin is added or removed; the rest of `SOUL.md` is yours. `local-coworker doctor` also warns when two installed skills share a name, since Hermes loads only one of a pair. There is one memory provider, project memory, and one context engine, Hermes's own.

### The Hermes patch

Hermes starts only its own packaged engine and decides every model's launch settings in code. A second patch holds the changes of 1.5: each conversation gets its own context window, a chat that cannot be shortened is kept, models without tool calling are offered no tools, `@` lists files, a bare `/` lists a short menu. The first patch adds three things:

- `local_runtime.engine_binary`: run a locally built engine instead.
- `runtimes/llamacpp/launch-profiles.json`: per-model launch settings as data (window, engine options, image projector). Local Coworker writes this file. A profile applies only while the engine it was measured on is configured.
- `/effort` as a second name for `/reasoning`.

### Voice

Speech and listening both run on the CPU, so they never compete with the chat model for the GPU.

- **Listening** defaults to NVIDIA's Nemotron streaming model (ONNX, 730 MB). On the test host it transcribed an eight-second clip in about two seconds, with punctuation. It is English only; choose a Whisper model for other languages.
- **Text processing.** What you say is tidied before it becomes the message: spacing, capitals, and your own word list. Put one rule per line in `<install>/voice-dictionary.txt`, for example `desk dive => DeskDive`. Spoken commands ("new line", "comma") are available with `--commands` on the transcriber.
- **Speaking** defaults to Qwen3-TTS, which copies a voice from a short clip you record. Piper and KittenTTS are much lighter.

### Speed verdicts

Before a download only the file size is known, so the verdict is coarse: *fits on the GPU*, *runs with part on the CPU*, *larger than memory*, or *does not fit*. `config/hardware/` holds settings measured on real hardware; on a matching machine they are used as they are. On any other machine Local Coworker writes an estimate, marks it as one, and `local-coworker doctor` lists it until it has been checked.

### What was measured

On the test host, one browser task (open a page, click a link, report the heading) took 100 s on Qwen3.8 27B before tuning, 75 s after, and 17 to 25 s on Qwen4 35B-A3B at low reasoning once the model was loaded (33 to 84 s when the run also had to load it). The tools took about a second of each run; the model took the rest. That is why the installer prefers Qwen4 on hardware that can run it and sets it to think briefly. `agent/checks/speed/` has the scripts.

## What has been tested, and what has not

On one host (Ryzen 9 9950X, 60 GiB RAM, RTX 4000 Ada 20 GiB, Ubuntu 24.04, X11):

- The unit tests, including hostile inputs: `python3 -m unittest discover -s tests`.
- The full-screen interface driven through a pseudo-terminal with real key presses: `python3 tests/drive_tui.py`.
- A full `--dry-run` through every way of asking questions.
- `local-coworker models verify`: all seven catalogue models match Hugging Face by repository, file path and byte size.
- `local-coworker doctor` against the hand-built install Local Coworker was extracted from.
- The release path, on this machine against a local server: a release built from a commit, installed by `get.sh`, updated from an older version with `local-coworker update`, and refused after the archive was changed.
- `local-coworker uninstall` on throwaway folders only: the default, `--purge`, links that point elsewhere, and folders it must refuse. It has not been run on a real install.
- These steps run for real: models (linking existing files that match their pinned checksums, downloading one that did not), keys, roles, agent files, voice typing, trace log. The launch profile Local Coworker wrote equals the hand-built one. A sentence spoken by Local Coworker's speech engine came back from voice typing word for word; a recording of a person came back as punctuated text that nobody has checked against a script.
- Every patch applies to a clean checkout at its pinned commit.

CI, on every push: the unit tests on Python 3.9, 3.12 and 3.13 with a static check; a clean-room install in bare Ubuntu 22.04, Ubuntu 24.04, Debian 12 and Fedora 43 containers that are given only the packages `config/dependencies.json` declares (Python 3.10 to 3.14); and a full install on a fresh virtual machine with no GPU, followed by voice typing, every skill pack, the extra plugins and the add-ons. Separately, when the engine's pin or patches change and once a week, the engine is built in NVIDIA's CUDA 12.4, 12.8, 13.0 and 13.5 containers. See the Actions tab for the current state, and [docs/reproducibility.md](docs/reproducibility.md) for what each of these does and does not establish.

Not tested:

- **A complete local-model install on a clean machine with a GPU.** The pieces have been checked separately: the agent installs in four bare distributions, and the engine compiles, links and reports its build number under CUDA 12.4, 12.8, 13.0 and 13.5 in clean containers. What no clean machine has done is run that engine on a GPU, build DeskDive, or download a full set of models. Expect to fix something the first time, and please report it.
- Any GPU other than the RTX 4000 Ada, any AMD or Intel GPU, Wayland, macOS, Windows.
- The spoken-replies step as Local Coworker runs it. The add-ons and skill-packs steps run only in CI, not on the test host.
- Any of the pack skills or extra plugins in a real conversation. They install and load; nobody has yet asked the agent to use one, so the roles in the skill map are a design, not a measured result.
- Voice typing from a live microphone. Recorded audio was transcribed; `/voice on` in the chat was not exercised.
- Models found through llmfit or Hugging Face: Local Coworker checks that they fit and have a chat template, not that they call tools well.

## Layout

```
local-coworker/
├── install.sh, get.sh      install from this folder, or download a release first
├── bin/local-coworker      the one command: opens the chat, installs, checks, updates
├── config/                 what can be changed without touching code
│   ├── models.json         the tested models
│   ├── skills.json         which skill has which job
│   ├── versions.json       every upstream version and checksum
│   ├── dependencies.json   what is needed from the machine
│   └── hardware/           measured model settings, one file per machine
├── src/local_coworker/     the program (Python, standard library only)
│   ├── llm/                models: catalogue, cloud providers, what fits, how each is started and tested
│   ├── install/            installing, updating and removing; steps/ has one file per part
│   ├── interface/          the questions: full screen, boxes or plain prompts
│   ├── handlers/           errors, health checks, the report for an issue
│   ├── utils/              commands, downloads, the hardware scan
│   └── cli.py              the command line
├── agent/                  what is copied into the agent
│   ├── prompts/            its standing instructions
│   ├── skills/, plugins/   its skills and chat commands
│   ├── skins/              the chat's name and banner
│   ├── scripts/            launchers and helpers
│   └── checks/             speed, vision and tool checks
├── patches/                changes to Hermes, Tandem.cpp, DeskDive and Ponytail
├── requirements/           locked Python and npm packages
├── examples/               an answers file for an install without questions
├── tests/                  unit tests and the interface driver
├── scripts/                release build, container tests, generated docs pages
└── docs/                   the documentation (mkdocs.yml and docs-site/ build the site)
```

The settings are JSON and not YAML because the installer runs before any package is installed, and Python reads JSON by itself.

Why Python's standard library and not TypeScript or Rust: an installer has to run before anything is installed. A Node interface would need Node first; a Rust one would need a compiler, or prebuilt binaries and a signing pipeline. Python 3 with `curses` is already on the machines this targets.

## Acknowledgements

<!-- --8<-- [start:acknowledgements] -->
Local Coworker is an installer and a set of joins. Nearly everything it installs is other people's work, fetched from their own repositories and left under their licences. This project adds the installer, three sets of patches, three plugins, five skills, and the checks that hold the whole thing together.

| Whose work | What it is here | What this project changed |
|---|---|---|
| [Hermes Agent](https://github.com/NousResearch/hermes-agent), Nous Research | The agent: chat, tools, skills, plugins, the model router | Two patches. The first: launch settings read from a data file, the engine's own environment, and `/effort` as another name for `/reasoning`. The second, new in 1.5: a context window for every agent, a short `/` menu, files under `@`, tools that follow the model, and workers that get your own words and do not go in circles |
| [Tandem.cpp](https://github.com/ewhacc/tandem.cpp) by ewhacc, a fork of [llama.cpp](https://github.com/ggml-org/llama.cpp) by Georgi Gerganov and contributors | The model engine, which keeps part of a large model on the CPU | Two small patches: a guard in the expert cache, and support for ternary models on the GPU |
| [DeskDive](https://github.com/lymvista/DeskDive) by lymvista | Desktop control | Four patches, described in [docs/desktop-and-browser.md](docs/desktop-and-browser.md): steering from its on-screen bar, a time limit for slow local models, a clean end to a session with actions that return their screenshot, and no wait after opening a page |
| [Playwright MCP](https://github.com/microsoft/playwright-mcp), Microsoft | Web pages, in a browser of its own | Nothing. The same page explains how it and DeskDive divide the work |
| [Ponytail](https://github.com/DietrichGebert/ponytail) by DietrichGebert, [Superpowers](https://github.com/obra/superpowers) by obra, [Humanizer](https://github.com/blader/humanizer) by blader, [Caveman](https://github.com/JuliusBrussee/caveman) by Julius Brussee | Workflow add-ons | Superpowers: one line in an example that printed the whole environment is replaced. Humanizer: renamed `humanizer-upstream`, because Hermes ships a skill called `humanizer` |
| Hermes's official plugins: `advanced-delegation`, `bubblewrap`, `hermes-security` | Worker routes, a sandbox, a security reviewer | Nothing |
| [obsidian-skills](https://github.com/obsidianmd/obsidian-skills) by Obsidian | The `obsidian` plugin: working with the notes vault | Nothing |
| [awesome-copilot](https://github.com/github/awesome-copilot) by GitHub and contributors | The `doublecheck` skill | The note for running on Hermes |
| [research-hound](https://github.com/AlveeeRahman/research-hound), composed from [scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills) by K-Dense AI; [agent-oracle](https://github.com/AlveeeRahman/agent-oracle), after [Agent-Skills-for-Context-Engineering](https://github.com/muratcankoylan/Agent-Skills-for-Context-Engineering) by Muratcan Koylan; [skill-vision](https://github.com/AlveeeRahman/skill-vision) | Research, agent design, skill checking | Nothing here; their own repositories say what they changed |
| [anthropics/skills](https://github.com/anthropics/skills) | Word, PowerPoint and Excel files; writing skills and MCP servers | A note added to each for running on Hermes |
| [claude-skills](https://github.com/alirezarezvani/claude-skills) by Alireza Rezvani | Multi-agent workflows, skill tests, MCP servers from OpenAPI | The same note |
| [openai/skills](https://github.com/openai/skills) | The `security-best-practices` skill | The same note; a file for another program is left out |
| [blender-skills](https://github.com/EL4CTEO/blender-skills) by EL4CTEO; [webgl-animation-skills](https://github.com/iart-ai/webgl-animation-skills) by iart.ai | Blender; Three.js | The same note |
| [huggingface/skills](https://github.com/huggingface/skills); [scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills) by K-Dense AI | The `huggingface` and `machine-learning` skills | Nine of the first joined into one skill, three of the second into another, each with a page that leads to the parts |
| Hermes's optional skills, among them `grill-me` after Matt Pocock's [grilling skill](https://github.com/mattpocock/skills) | A wiki, paper writing, a plan interview, structural code search | Nothing |
| [Agent-Reach](https://github.com/Panniantong/Agent-Reach) by Panniantong | The idea behind the `agent-reach` skill | Rewritten for Hermes's tools as a short skill; it ships in this repository |
| [llmfit](https://github.com/AlexsJones/llmfit) by Alex Jones | Model suggestions for your hardware | Nothing |
| [Qwen3-TTS](https://pypi.org/project/qwen-tts/) and the Qwen models, Alibaba; Nemotron speech recognition and NeMo Relay, NVIDIA, with ONNX packaging by Microsoft; [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and Whisper; Piper; KittenTTS | Speech, voice typing, the local trace log | Nothing |
| The publishers of the model files in the catalogue, [Unsloth](https://huggingface.co/unsloth) among them | The models | Nothing. Each is pinned to a revision and checksum |

Ideas taken from elsewhere:

- **[Odysseus](https://github.com/odysseus-dev/odysseus)** showed that a model "cookbook" built on llmfit makes choosing a model approachable. The catalogue and `local-coworker models` follow that example.
- **Claude Code, Codex CLI, Gemini CLI, OpenCode and Open WebUI.** Their install scripts, release workflows and documentation were read before the one-line installer, `local-coworker update`, `local-coworker uninstall` and `local-coworker report` were written. [docs/lifecycle.md](docs/lifecycle.md) is the result.
- **Vangala, Adibifar, Gehani and Malik,** *AI-Generated Code Is Not Reproducible (Yet)*, [arXiv:2512.22387](https://arxiv.org/abs/2512.22387). Its test is the one this repository holds itself to: [docs/reproducibility.md](docs/reproducibility.md).
- **OpenSSF Scorecard and Sigstore** for the repository's own checks and for release provenance.

Most of the code in this repository was written by an AI coding agent (Claude, through Claude Code), directed and reviewed by the maintainer. The reproducibility page says what was done about the weaknesses that brings.

If your work is used here and is not named, or is named wrongly, please open an issue.

Third-party code is fetched from its own repository at install time and keeps its own licence: see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Model weights are downloaded from their publishers and keep theirs; two catalogue entries are labelled by their publisher as uncensored and are never selected by default.
<!-- --8<-- [end:acknowledgements] -->

## Name and logo

The code is under the MIT licence in [LICENSE](LICENSE). The local-coworker name and the Ember logo in `docs/assets/` are not covered by that licence. You are welcome to use them to point to this project, but please don't use them as the name or logo of your own fork or product. Release archives and GitHub's source downloads leave `docs/assets/` out, so an install never carries them.
