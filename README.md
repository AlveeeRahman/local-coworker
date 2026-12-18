<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.png">
    <img src="docs/assets/banner-light.png" alt="local-coworker banner: Ember, a small amber flame with a face sitting on a heatsink, beside the words: Easy, plug-and-play local Hermes Agent. A private AI coworker on your own Linux PC and NVIDIA GPU, installed by one command." width="100%">
  </picture>
</p>

# Local Coworker

<p align="center"><b>Easy, plug-and-play local Hermes Agent: a private AI coworker on your own machine, installed by one command.</b></p>

<p align="center">
  <a href="https://github.com/AlveeeRahman/local-coworker/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/AlveeeRahman/local-coworker?label=release"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/github/license/AlveeeRahman/local-coworker"></a>
  <img alt="Python 3.9 or newer" src="https://img.shields.io/badge/python-3.9%2B-3776AB">
  <img alt="Linux x86_64" src="https://img.shields.io/badge/platform-Linux%20x86__64-555">
</p>
<p align="center">
  <a href="https://github.com/AlveeeRahman/local-coworker/actions/workflows/ci.yml"><img alt="CI: tests, clean-room installs, full install" src="https://img.shields.io/github/actions/workflow/status/AlveeeRahman/local-coworker/ci.yml?branch=main&label=CI"></a>
  <a href="https://github.com/AlveeeRahman/local-coworker/actions/workflows/cuda-build.yml"><img alt="Engine build under CUDA" src="https://img.shields.io/github/actions/workflow/status/AlveeeRahman/local-coworker/cuda-build.yml?branch=main&label=CUDA%20build"></a>
  <a href="https://github.com/AlveeeRahman/local-coworker/actions/workflows/codeql.yml"><img alt="CodeQL" src="https://img.shields.io/github/actions/workflow/status/AlveeeRahman/local-coworker/codeql.yml?branch=main&label=CodeQL"></a>
</p>
<p align="center">
  <a href="https://github.com/NousResearch/hermes-agent"><img alt="Agent: Hermes Agent 1.0.4" src="https://img.shields.io/badge/agent-Hermes%20Agent%201.0.4-555"></a>
  <img alt="Engines: Tandem.cpp or llama.cpp" src="https://img.shields.io/badge/engines-Tandem.cpp%20%7C%20llama.cpp-555">
  <a href="docs/reproducibility.md"><img alt="Engine build-tested under CUDA 12.4, 12.8, 13.0 and 13.5" src="https://img.shields.io/badge/CUDA%20build--tested-12.4%20%7C%2012.8%20%7C%2013.0%20%7C%2013.5-76B900"></a>
  <a href="docs/reproducibility.md"><img alt="Clean-room installs on Ubuntu, Debian and Fedora" src="https://img.shields.io/badge/clean--room%20install-Ubuntu%20%7C%20Debian%20%7C%20Fedora-555"></a>
  <a href="docs/lifecycle.md"><img alt="Releases carry Sigstore build provenance" src="https://img.shields.io/badge/releases-Sigstore%20provenance-555"></a>
</p>

One script that installs a private AI coworker on your own machine: [Hermes Agent](https://github.com/NousResearch/hermes-agent) running local models, with project memory, a web browser, desktop control and voice. It reproduces a setup that was built and tested by hand on one workstation, so the next machine does not need the same week of work.

**Linux x86_64 only for now.** macOS and Windows are not supported yet, and testers are wanted: see [CONTRIBUTING.md](CONTRIBUTING.md).

This is an independent project. It is not made or endorsed by Nous Research; it installs their open-source agent and adds to it.

## Install

```bash
curl -fsSL https://github.com/AlveeeRahman/local-coworker/releases/latest/download/get.sh | bash
```

That script downloads the latest release, checks it against the SHA-256 written inside the script itself, unpacks it under `~/.local/share/local-coworker` and starts the installer. It never runs `sudo`. To read it before running it, or to check a release's build provenance yourself, see [docs/lifecycle.md](docs/lifecycle.md).

If that address answers "Not Found", no release has been published yet; install from source.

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
./install.sh --answers my.json    # read the answers from a file (docs/answers.example.json)
./install.sh --models-from ~/models   # link model files you already have instead of downloading
./install.sh --ui plain           # numbered prompts; also: tui (default), dialog (whiptail), none
```

With the one-line install the same options go after `bash -s --`, for example `curl -fsSL .../get.sh | bash -s -- --dry-run`.

Everything goes into one folder (default `~/coworker`) plus five links in `~/.local/bin`: `coworker`, `hermes-coworker`, `hermes-loop`, `hermes-brain` and `kit`. A link that already belongs to another install is left alone. The one-line installer keeps the kit itself in `~/.local/share/local-coworker`. Three other things are written outside those folders: a one-line note of where the install is (`~/.config/local-coworker/root`), the download caches of `uv` and `npm`, and, if `~/.local/bin` is not on your `PATH`, one line that Hermes's installer adds to your shell's startup file.

**Needs:** Python 3.9+, `git` 2.25+, `curl` and `libatomic1`. An NVIDIA GPU with `cmake`, `gcc`, `g++`, `make` and the CUDA toolkit (`nvcc`) to build the Tandem engine; Rust 1.89+ for desktop control. The full list, with package names for Ubuntu, Debian and Fedora, is [docs/dependencies.md](docs/dependencies.md); `kit deps` checks it against your machine, and the installer names everything that is missing before it changes anything.

## What it asks

| Step | Question | Default |
|---|---|---|
| Location | Install folder | `~/coworker` |
| Models | Local models, cloud models, or both | Local |
| | Engine: Tandem, or Hermes's own llama.cpp | Tandem, when it can be built |
| | Which tested models | The ones recommended for this machine |
| | Look for others | Only if nothing recommended fits |
| | Read images and screenshots | Yes |
| | Context window: automatic, 272K, 128K, 65K or 32K tokens | Automatic: the largest that fits, up to 272K |
| Cloud keys | Anthropic, OpenAI, OpenRouter, Gemini, Hugging Face token | None |
| Tools | Memory, add-ons, skill packs, browser | On |
| | Desktop control, spoken replies, voice typing, trace log, start at login | Off |
| Voice | Which voice speaks, which model listens | Qwen3-TTS, Nemotron |
| Review | Install, change something, or cancel | |

**Engine.** Tandem keeps a large model's experts in RAM and caches the busiest on the GPU, so a model bigger than the GPU still runs fast. Hermes's own llama.cpp needs nothing built and is best when the model fits on the GPU.

**Context window.** How much a model keeps in view at once. Each token in the window takes GPU memory, and how much depends on the model: the installer reads each model's header, works out what one token costs, and picks the largest of 272K, 200K, 128K, 65K and 32K whose cache fits beside the model. On the 20 GiB test host that gives the default model (Qwen4 35B-A3B, whose experts sit on the CPU) 272K, and a dense 27B model 65K. The second number is a real limit, not caution: forced to 128K, that model still loaded but ran at 10 tokens a second instead of 18, because more of it had to move off the GPU. You can pick a fixed size at the question, or later with `kit profiles --context 131072`, for one model with `--model ID`, or back to automatic with `--context auto`; restart the agent afterwards. The automatic rule is calibrated on those two measurements from one machine, so on other hardware treat its choice as an estimate, which is how the installer labels it.

**Finding other models.** Three ways: [llmfit](https://github.com/AlexsJones/llmfit) scores models for your hardware; Hugging Face's trending list, filtered to what fits; or a link you paste. A link can be a repository (`user/repo`), one file (`.../blob/main/model.gguf`), a folder (`.../tree/main/UD-IQ4_XS`) or `hf.co/user/repo:Q4_K_M`. The kit reads the file's header over the network, without downloading it, to tell what kind of model it is before judging the fit.

**Keys** are written to `<install>/.env` with mode 600 and nowhere else.

## Afterwards

```bash
coworker                        # open the chat
kit doctor                      # what works, what does not, and the command that fixes it
kit doctor --live               # also loads the default model and asks it to answer
kit default <id> --effort low   # the default model and how hard it thinks
kit add model                   # from the catalogue, or: kit add model hf.co/user/repo:Q4_K_M
kit add desktop                 # also: browser, voice, listen, traces, addons, skills, key, engine, service
kit add skills doublecheck pm-ba # only some skill packs; `kit remove skills` takes them out again
kit add listen --asr whisper-small    # a different recogniser; kit add voice --tts piper
kit remove model <id>           # also: browser, desktop, voice
kit models catalog              # the tested models, judged for this machine
kit models llmfit [coding]      # llmfit's picks for this hardware
kit models suggest [words]      # trending Hugging Face models that fit
kit models inspect <link>       # size, type and verdict for a link, before downloading
kit list                        # what the kit installed
kit repin                       # after a `hermes update`: back to the tested version, patch re-applied
kit adopt --root <folder>       # take over an install that was set up by hand
kit update                      # replace the kit with the newest release and bring the install in line
kit report                      # a description of the install that is safe to paste into an issue
kit uninstall                   # remove the program; your notes, keys and settings stay unless --purge
```

How this project is held to reproducibility, given that an AI agent wrote most of it: [docs/reproducibility.md](docs/reproducibility.md). How the browser and desktop tools work together, and what was changed in DeskDive: [docs/desktop-and-browser.md](docs/desktop-and-browser.md). Something not working: [docs/troubleshooting.md](docs/troubleshooting.md). Updating and removing: [docs/lifecycle.md](docs/lifecycle.md). What contacts the network and what is collected (by this kit: nothing): [docs/network-and-privacy.md](docs/network-and-privacy.md).

In the chat:

| Command | Does |
|---|---|
| `/model` | Switch between installed models. One model is loaded at a time on a single GPU |
| `/effort low` | How hard the model thinks: `none`, `low`, `medium`, `high`. Add `--global` to keep it. Same as Hermes's `/reasoning` |
| `/voice on` | Voice typing, when it is installed |
| `/goal <what done looks like>` | Keep working toward a goal for up to eight turns |

A browser or desktop request is an ordinary message: "open example.com and tell me the heading", "open Files and go to Downloads". While the agent controls the desktop a bar appears at the top of the screen. Typing in the bar steers the task, moving the mouse or pressing a key takes control back, Stop ends it and removes the bar.

## What gets installed

| Part | What | Pinned by |
|---|---|---|
| Agent | Hermes Agent v1.0.4, with one patch (below) | commit, and a SHA-256 of its installer |
| Engine | [Tandem.cpp](https://github.com/ewhacc/tandem.cpp) v0.7.2, built locally; or Hermes's own llama.cpp | commit |
| Models | Your choice. Tested: Qwen4 35B-A3B, Qwen3.8 27B, GLM-5.3-Flash, Inkling 2 Mini, Muse Glimmer 30B | repository commit, size and SHA-256 per file |
| Memory | Project Brain: Markdown notes in an Obsidian-style vault, searched with SQLite FTS5 | in this repository |
| Browser | Playwright MCP 0.0.87, driving a browser already on the machine | npm lock file with integrity hashes |
| Desktop | [DeskDive](https://github.com/lymvista/DeskDive) as an MCP server, with three patches proposed upstream ([#95](https://github.com/lymvista/DeskDive/pull/95), [#102](https://github.com/lymvista/DeskDive/issues/102)) | commit |
| Spoken replies | Qwen3-TTS 1.7B on the CPU (default), or Piper, or KittenTTS | hash-locked packages; weights by commit and SHA-256 |
| Voice typing | Nemotron streaming 0.6B on the CPU (default, English), or Whisper base to large-v3 turbo | hash-locked packages; model by commit and SHA-256 |
| Add-ons | Ponytail, Superpowers, Humanizer, Caveman; Hermes's `advanced-delegation`, `obsidian` and `agent-importers` plugins (`coworker import-agent` brings a Claude Code, Codex or Cursor setup across) | commit |
| Skill packs | Nineteen skills in nine packs (listed below) | commit |
| Extra plugins | planning-with-files, hermes-lcm, bubblewrap (sandbox), hermes-security; each off until you pick it | commit |
| Model advice | [llmfit](https://github.com/AlexsJones/llmfit), only when you ask for suggestions | version (see SECURITY.md) |
| Trace log | NVIDIA NeMo Relay, built into Hermes, writing to a local file | configuration only |

`pins.json` and `locks/` hold every pin. Patches live in `patches/` and each is applied once. [SECURITY.md](SECURITY.md) says what is verified and what is not.

The desktop-control patches ship with this project whatever happens upstream. When DeskDive releases a version that includes them, or changes the same code, the pin and the patches here are updated together and tested before they change.

### Skills and plugins this project adds

Four skills and two plugins ship in this repository. Nothing from anyone's personal setup is included.

| Name | Kind | What it does |
|---|---|---|
| `engineering-loop` | skill | Reproduce, change, verify, and leave evidence, without waiting for a prompt between steps |
| `project-brain` | skill and plugin | Per-project memory: recalls relevant notes at the start of a turn, saves decisions on request |
| `desktop-control` | skill and plugin | When to use the browser tools or the desktop tools, and how to act safely; keeps the desktop bar in step with the chat |
| `agent-reach` | skill | Web research on a budget: search, read at most five pages, verify, save a note. Adapted for Hermes from [Agent-Reach](https://github.com/Panniantong/Agent-Reach) (MIT) |

### Skill packs

Fetched at install time from their own repositories, each at a pinned commit, and put in `skills/upstream/` with the licence and a note of where they came from. The installer asks which packs you want; all are on by default.

| Pack | Skills | For | From |
|---|---|---|---|
| `doublecheck` | `doublecheck` | Checking an answer's claims against sources it can link | [github/awesome-copilot](https://github.com/github/awesome-copilot/tree/main/skills/doublecheck), MIT |
| `research-hound` | `research-hound` | Literature review, citation checks, scientific writing and evaluation | [AlveeeRahman/research-hound](https://github.com/AlveeeRahman/research-hound), MIT |
| `skill-vision` | `skill-vision` | Validating, testing and scoring agent skills | [AlveeeRahman/skill-vision](https://github.com/AlveeeRahman/skill-vision), MIT |
| `agent-oracle` | `agent-oracle` | Designing and debugging multi-agent and long-running agent systems | [AlveeeRahman/agent-oracle](https://github.com/AlveeeRahman/agent-oracle), MIT |
| `pm-ba` | `market-research`, `meeting-synthesizer`, `prd-generator`, `stakeholder-updates`, `user-story-writer` | Product and business-analysis writing | [luckybajaj22031996/pm-ba-claude-skills](https://github.com/luckybajaj22031996/pm-ba-claude-skills), MIT |
| `hermes-optional` | `llm-wiki`, `research-paper-writing`, `grill-me`, `ast-grep` | A markdown knowledge base, ML paper writing, a plan interview, structural code search | Hermes Agent's own optional skills, copied from the pinned checkout (nothing is fetched), MIT |
| `avoid-ai-writing` | `avoid-ai-writing` | Finding AI writing patterns with a rule-based detector, and rewriting them | [conorbronsdon/avoid-ai-writing](https://github.com/conorbronsdon/avoid-ai-writing), MIT |
| `documents` | `docx`, `pptx`, `xlsx` | Creating and editing Word, PowerPoint and Excel files on this machine. Their `pdf` skill is left out because Hermes ships its own skill of that name | [anthropics/skills](https://github.com/anthropics/skills), Apache-2.0 |
| `security-review` | `security-threat-model`, `security-best-practices` | A threat model of a repository; a security review of Python, JavaScript or Go code | [openai/skills](https://github.com/openai/skills), Apache-2.0 |

The first nine and the four from Hermes load through Hermes's own skill reader and pass its skill scanner without a blocking finding (`skill-vision` is rated *caution* because its security scorer names dangerous functions in order to look for them). `avoid-ai-writing` is installed and listed in CI but has not been through that scanner here. The five `pm-ba` skills were written for claude.ai and point at folders that only exist there, so the installer adds a short "Running on Hermes" note to each. The three `documents` skills were written for a sandbox with their tools preinstalled; here they need LibreOffice, pandoc and poppler for some jobs (`kit deps` shows which are present) and a few Python and npm libraries, none of which the installer adds, so the installer gives each a note telling the agent to check first and say what is missing. `doublecheck`, `market-research` and `agent-reach` need Hermes's web search to be set up. A skill of the same name that your install already has is left alone.

Left out on purpose: Hermes's optional `pr-lens` skill, because it runs an npm package at whatever version is newest when it is used, which nothing here could pin.

### Extra plugins

A plugin acts on every turn, so none is on unless you pick it at the "Extra plugins" question or with `kit add plugins <name>`. `kit remove plugins <name>` disables it, undoes its settings and deletes its files.

| Plugin | What it does | From | Know before you turn it on |
|---|---|---|---|
| `planning-with-files` | Keeps a plan, findings and progress in files in the project and shows the active plan to the agent each turn; start one with `/pwf` | [OthmanAdi/planning-with-files](https://github.com/OthmanAdi/planning-with-files) v3.33.0, MIT | It adds its plan to every turn of a project that has one |
| `bubblewrap` | Runs every command the agent issues inside a sandbox: the system read-only, the working folder writable, your keys and the agent's own folder hidden | Hermes's official plugins, v1.5.5, MIT | Needs `bwrap` 0.9 and permission to create user namespaces, which Ubuntu 24.04 restricts by default. The installer tries a sandbox first and refuses to turn the plugin on if it does not start, because a sandbox that cannot start leaves the agent unable to run anything. No system-call filter; network is all or nothing |
| `hermes-security` | Reviews a repository for security bugs with several reviewers, keeps the evidence and exports a report | Hermes's official plugins, v0.1.6, Apache-2.0 | Up to ten reviewers at once is slow on one local model. Its dependency check sends package names to api.osv.dev; the installer turns that off |
| `hermes-lcm` | Replaces Hermes's context compression with a store the agent can search and expand, so detail from early in a long chat can be recovered | [stephenschoettler/hermes-lcm](https://github.com/stephenschoettler/hermes-lcm) v1.0.0-rc.1, MIT | It is a release candidate that replaces a core part of Hermes, and its authors list Hermes below 1.0 as supported while this kit pins 1.0.4. Treat it as experimental |

CI installs both at their pinned commits on Hermes 1.0.4 and runs Hermes's own `plugins doctor` on each. `planning-with-files` passes cleanly: 4 tools and 3 hooks registered. `hermes-lcm` imports and registers its 3 hooks, but the doctor reports that none of the 15 tools its manifest declares were registered the ordinary way (the plugin says it offers them through the context engine instead), so whether the agent can reach its recall tools on this Hermes is not established. Neither has been used in a conversation here.

### One role for each skill

Several of these skills cover neighbouring ground: three can tidy prose, three can plan, five can look things up. So that they do not compete, `catalog/skill-map.json` gives each one a job, and `kit` writes the entries that are actually installed into the agent's `SOUL.md` as a short "Which skill for which job" section, in the order they should be tried. It is rewritten whenever a pack or plugin is added or removed; the rest of `SOUL.md` is yours. `kit doctor` also warns when two installed skills share a name, since Hermes loads only one of a pair. Two things are single by construction: one memory provider (project memory) and one context engine (Hermes's own, or `hermes-lcm` if you choose it).

### The Hermes patch

Hermes starts only its own packaged engine and decides every model's launch settings in code. The patch adds three things:

- `local_runtime.engine_binary`: run a locally built engine instead.
- `runtimes/llamacpp/launch-profiles.json`: per-model launch settings as data (window, engine options, image projector). The kit writes this file. A profile applies only while the engine it was measured on is configured.
- `/effort` as a second name for `/reasoning`.

### Voice

Speech and listening both run on the CPU, so they never compete with the chat model for the GPU.

- **Listening** defaults to NVIDIA's Nemotron streaming model (ONNX, 730 MB). On the test host it transcribed an eight-second clip in about two seconds, with punctuation. It is English only; choose a Whisper model for other languages.
- **Text processing.** What you say is tidied before it becomes the message: spacing, capitals, and your own word list. Put one rule per line in `<install>/voice-dictionary.txt`, for example `desk dive => DeskDive`. Spoken commands ("new line", "comma") are available with `--commands` on the transcriber.
- **Speaking** defaults to Qwen3-TTS, which copies a voice from a short clip you record. Piper and KittenTTS are much lighter.

### Speed verdicts

Before a download only the file size is known, so the verdict is coarse: *fits on the GPU*, *runs with part on the CPU*, *larger than memory*, or *does not fit*. `profiles/` holds settings measured on real hardware; on a matching machine they are used as they are. On any other machine the kit writes an estimate, marks it as one, and `kit doctor` lists it until it has been checked.

### What was measured

On the test host, one browser task (open a page, click a link, report the heading) took 100 s on Qwen3.8 27B before tuning, 75 s after, and 17 to 25 s on Qwen4 35B-A3B at low reasoning once the model was loaded (33 to 84 s when the run also had to load it). The tools took about a second of each run; the model took the rest. That is why the installer prefers Qwen4 on hardware that can run it and sets it to think briefly. `overlay/checks/speed/` has the scripts.

## What has been tested, and what has not

On one host (Ryzen 9 9950X, 60 GiB RAM, RTX 4000 Ada 20 GiB, Ubuntu 24.04, X11):

- The unit tests, including hostile inputs: `python3 -m unittest discover -s tests`.
- The full-screen interface driven through a pseudo-terminal with real key presses: `python3 tests/drive_tui.py`.
- A full `--dry-run` through every way of asking questions.
- `kit models verify`: all seven catalogue models match Hugging Face by repository, file path and byte size.
- `kit doctor` against the hand-built install this kit was extracted from.
- The release path, on this machine against a local server: a release built from a commit, installed by `get.sh`, updated from an older kit with `kit update`, and refused after the archive was changed.
- `kit uninstall` on throwaway folders only: the default, `--purge`, links that point elsewhere, and folders it must refuse. It has not been run on a real install.
- These stages run for real: models (linking existing files that match their pinned checksums, downloading one that did not), keys, roles, overlay, voice typing, trace log. The launch profile the kit wrote equals the hand-built one. A sentence spoken by the kit's speech engine came back from voice typing word for word; a recording of a person came back as punctuated text that nobody has checked against a script.
- Every patch applies to a clean checkout at its pinned commit.

CI, on every push: the unit tests on Python 3.9, 3.12 and 3.13 with a static check; a clean-room install in bare Ubuntu 22.04, Ubuntu 24.04, Debian 12 and Fedora 43 containers that are given only the packages `dependencies.json` declares (Python 3.10 to 3.14); and a full install on a fresh virtual machine with no GPU, followed by voice typing, every skill pack, the extra plugins and the add-ons. Separately, when the engine's pin or patches change and once a week, the engine is built in NVIDIA's CUDA 12.4, 12.8, 13.0 and 13.5 containers. See the Actions tab for the current state, and [docs/reproducibility.md](docs/reproducibility.md) for what each of these does and does not establish.

Not tested:

- **A complete local-model install on a clean machine with a GPU.** The pieces have been checked separately: the agent installs in four bare distributions, and the engine compiles, links and reports its build number under CUDA 12.4, 12.8, 13.0 and 13.5 in clean containers. What no clean machine has done is run that engine on a GPU, build DeskDive, or download a full set of models. Expect to fix something the first time, and please report it.
- Any GPU other than the RTX 4000 Ada, any AMD or Intel GPU, Wayland, macOS, Windows.
- The spoken-replies stage as the kit runs it. The add-ons and skill-packs stages run only in CI, not on the test host.
- Any of the pack skills or extra plugins in a real conversation. They install and load; nobody has yet asked the agent to use one, so the roles in the skill map are a design, not a measured result.
- Voice typing from a live microphone. Recorded audio was transcribed; `/voice on` in the chat was not exercised.
- Models found through llmfit or Hugging Face: the kit checks that they fit and have a chat template, not that they call tools well.

## Layout

```
get.sh              the one-line installer: downloads a release, checks it, starts install.sh
install.sh          entry point
kit.sh              the `kit` command
kit/                the installer (Python, standard library only)
pins.json           every upstream version and checksum
locks/              hash-locked npm and Python dependency sets
catalog/models.json tested models
profiles/           measured launch settings, one file per hardware
patches/            hermes-agent, tandem.cpp, deskdive
overlay/            launchers, plugins, skills and checks copied into the install
tests/              unit tests and the interface driver
dependencies.json   everything the kit needs from the machine; checked by a test, the installer and CI
docs/               reproducibility, dependencies, troubleshooting, installing and removing, network and privacy
scripts/            build-release.sh, and the container tests: clean-room.sh and cuda-build-check.sh
```

Why Python's standard library and not TypeScript or Rust: an installer has to run before anything is installed. A Node interface would need Node first; a Rust one would need a compiler, or prebuilt binaries and a signing pipeline. Python 3 with `curses` is already on the machines this targets.

## Acknowledgements

Local Coworker is an installer and a set of joins. Nearly everything it installs is other people's work, fetched from their own repositories and left under their licences. This project adds the installer, three sets of patches, two plugins, four skills, and the checks that hold the whole thing together.

| Whose work | What it is here | What this project changed |
|---|---|---|
| [Hermes Agent](https://github.com/NousResearch/hermes-agent), Nous Research | The agent: chat, tools, skills, plugins, the model router | One patch: launch settings read from a data file, the engine's own environment, and `/effort` as another name for `/reasoning` |
| [Tandem.cpp](https://github.com/ewhacc/tandem.cpp) by ewhacc, a fork of [llama.cpp](https://github.com/ggml-org/llama.cpp) by Georgi Gerganov and contributors | The model engine, which keeps part of a large model on the CPU | Two small patches: a copy fallback for CUDA 12, and a guard in the expert cache |
| [DeskDive](https://github.com/lymvista/DeskDive) by lymvista | Desktop control | Three patches, described in [docs/desktop-and-browser.md](docs/desktop-and-browser.md): steering from its on-screen bar, a clean end to a session, and an action that returns its screenshot |
| [Playwright MCP](https://github.com/microsoft/playwright-mcp), Microsoft | Web pages, in a hidden browser | Nothing. The same page explains how it and DeskDive divide the work |
| [Ponytail](https://github.com/DietrichGebert/ponytail) by DietrichGebert, [Superpowers](https://github.com/obra/superpowers) by obra, [Humanizer](https://github.com/blader/humanizer) by blader, [Caveman](https://github.com/JuliusBrussee/caveman) by Julius Brussee | Workflow add-ons | Superpowers: one line in an example that printed the whole environment is replaced. Humanizer: renamed `humanizer-upstream`, because Hermes ships a skill called `humanizer` |
| Hermes's official plugins: `advanced-delegation`, `obsidian`, `agent-importers`, `bubblewrap`, `hermes-security` | Worker routes, vault access, importing another agent's setup, a sandbox, a security reviewer | Nothing |
| [doublecheck](https://github.com/github/awesome-copilot/tree/main/skills/doublecheck), from GitHub's awesome-copilot | Fact checking | Nothing |
| [research-hound](https://github.com/AlveeeRahman/research-hound), composed from [scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills) by K-Dense AI; [agent-oracle](https://github.com/AlveeeRahman/agent-oracle), after [Agent-Skills-for-Context-Engineering](https://github.com/muratcankoylan/Agent-Skills-for-Context-Engineering) by Muratcan Koylan; [skill-vision](https://github.com/AlveeeRahman/skill-vision) | Research, agent design, skill checking | Nothing here; their own repositories say what they changed |
| [pm-ba-claude-skills](https://github.com/luckybajaj22031996/pm-ba-claude-skills) by luckybajaj22031996 | Product and business-analysis documents | A note added to each for running outside claude.ai |
| [avoid-ai-writing](https://github.com/conorbronsdon/avoid-ai-writing) by Conor Bronsdon | Finding and removing AI writing patterns | Nothing |
| Document skills from [anthropics/skills](https://github.com/anthropics/skills); security skills from [openai/skills](https://github.com/openai/skills) | Word, PowerPoint and Excel files; threat models and security reviews | A note added to the document skills for running outside their sandbox |
| Hermes's optional skills, among them `grill-me` after Matt Pocock's [grilling skill](https://github.com/mattpocock/skills) | A wiki, paper writing, a plan interview, structural code search | Nothing |
| [planning-with-files](https://github.com/OthmanAdi/planning-with-files) by OthmanAdi; [hermes-lcm](https://github.com/stephenschoettler/hermes-lcm) by Stephen Schoettler and contributors, after the LCM paper by Ehrlich and Blackman | Optional plugins | Nothing |
| [Agent-Reach](https://github.com/Panniantong/Agent-Reach) by Panniantong | The idea behind the `agent-reach` skill | Rewritten for Hermes's tools as a short skill; it ships in this repository |
| [llmfit](https://github.com/AlexsJones/llmfit) by Alex Jones | Model suggestions for your hardware | Nothing |
| [Qwen3-TTS](https://pypi.org/project/qwen-tts/) and the Qwen models, Alibaba; Nemotron speech recognition and NeMo Relay, NVIDIA, with ONNX packaging by Microsoft; [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and Whisper; Piper; KittenTTS | Speech, voice typing, the local trace log | Nothing |
| The publishers of the model files in the catalogue, [Unsloth](https://huggingface.co/unsloth) among them | The models | Nothing. Each is pinned to a revision and checksum |

Ideas taken from elsewhere:

- **[Odysseus](https://github.com/odysseus-dev/odysseus)** showed that a model "cookbook" built on llmfit makes choosing a model approachable. The catalogue and `kit models` follow that example.
- **Claude Code, Codex CLI, Gemini CLI, OpenCode and Open WebUI.** Their install scripts, release workflows and documentation were read before the one-line installer, `kit update`, `kit uninstall` and `kit report` were written. [docs/lifecycle.md](docs/lifecycle.md) is the result.
- **Vangala, Adibifar, Gehani and Malik,** *AI-Generated Code Is Not Reproducible (Yet)*, [arXiv:2512.22387](https://arxiv.org/abs/2512.22387). Its test is the one this repository holds itself to: [docs/reproducibility.md](docs/reproducibility.md).
- **OpenSSF Scorecard and Sigstore** for the repository's own checks and for release provenance.

Most of the code in this repository was written by an AI coding agent (Claude, through Claude Code), directed and reviewed by the maintainer. The reproducibility page says what was done about the weaknesses that brings.

If your work is used here and is not named, or is named wrongly, please open an issue.

Third-party code is fetched from its own repository at install time and keeps its own licence: see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Model weights are downloaded from their publishers and keep theirs; two catalogue entries are labelled by their publisher as uncensored and are never selected by default.
