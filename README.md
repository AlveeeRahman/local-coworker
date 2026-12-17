# Coworker Kit

One folder that installs a local AI agent: [Hermes Agent](https://github.com/NousResearch/hermes-agent) with local models, project memory, a web browser, desktop control and voice. It reproduces a setup that was built and tested by hand on one workstation, so the next machine does not need the same week of work.

**Linux only for now.** macOS and Windows are not supported yet, and testers are wanted: see [CONTRIBUTING.md](CONTRIBUTING.md).

This is an independent project. It is not made or endorsed by Nous Research; it installs their open-source agent and adds to it. The name is a working title.

## Install

```bash
cd coworker-kit
./install.sh
```

The installer scans the machine, asks a few questions in full-screen boxes (plain prompts when `whiptail` is missing), shows the plan, and installs. Pressing Enter at every question gives a working local install. It never runs `sudo`.

```bash
./install.sh --dry-run            # print every command and file, change nothing
./install.sh --yes                # ask nothing, take every default
./install.sh --answers my.json    # read the answers from a file (see docs/answers.example.json)
./install.sh --models-from ~/models   # link model files you already have instead of downloading
```

Everything goes into one folder (default `~/coworker`) plus five links in `~/.local/bin`: `coworker`, `hermes-coworker`, `hermes-loop`, `hermes-brain` and `kit`.

**Needs:** Linux (x86_64), Python 3.9+, `git`, `curl`. An NVIDIA GPU with `cmake`, `gcc` and the CUDA toolkit (`nvcc`) to build the fast engine; Rust 1.89+ for desktop control. The installer names what is missing and how to get it.

## What it asks

| Question | Default | Notes |
|---|---|---|
| Install folder | `~/coworker` | |
| Local models, cloud models, or both | Local | |
| Which engine | Tandem | Tandem keeps a large model's experts in RAM, so a model bigger than the GPU still runs fast. The alternative is Hermes's own llama.cpp: nothing to build, best when the model fits on the GPU |
| Which local models | The recommended ones for this machine | Each line shows download size, whether it reads images, and a speed verdict |
| Look for others | No, unless nothing recommended fits | Three ways: [llmfit](https://github.com/AlexsJones/llmfit) scores models for your hardware, Hugging Face's trending list filtered to what fits, or a link you paste |
| Read images and screenshots | Yes | About 1 GB per model that has a projector |
| Cloud API keys | None | Anthropic, OpenAI, OpenRouter, Gemini, and a Hugging Face token for gated downloads |
| Tools | Memory, add-ons and browser on; desktop control, spoken replies, voice typing and start-at-login off | |

A pasted link can be a repository (`user/repo`), one file (`.../blob/main/model.gguf`), a folder (`.../tree/main/UD-IQ4_XS`) or `hf.co/user/repo:Q4_K_M`. The kit reads the file's header over the network, without downloading it, to tell what kind of model it is before judging the fit.

Keys are written to `<install>/.env` with mode 600 and nowhere else.

## Afterwards

```bash
coworker                      # open the chat. /model switches models.
kit doctor                    # what works, what does not, and the command that fixes it
kit doctor --live             # also loads the default model and asks it to answer
kit add model                 # pick from the catalogue, or: kit add model hf.co/user/repo:Q4_K_M
kit add desktop               # also: browser, voice, addons, key, engine, service
kit remove model <id>         # also: browser, desktop, voice
kit default <id> --effort low # set the default model and how hard it thinks
kit models catalog            # the kit's tested models, judged for this machine
kit models llmfit [coding]    # llmfit's scored picks for this hardware
kit models suggest [words]    # trending Hugging Face models that fit this machine
kit models inspect <link>     # size, type and verdict for a link, before downloading
kit list                      # what the kit installed
kit repin                     # after a `hermes update`: back to the tested version, patch re-applied
kit adopt --root <folder>     # take over an install that was set up by hand
```

In the chat:

| Command | Does |
|---|---|
| `/model` | Switch between installed models. One model is loaded at a time on a single GPU |
| `/effort low` | How hard the model thinks: `none`, `low`, `medium`, `high`. Add `--global` to keep it. Same as Hermes's `/reasoning` |
| `/voice on` | Voice typing, when it is installed |
| `/goal <what done looks like>` | Keep working toward a goal for up to eight turns |

A browser or desktop request is an ordinary message: "open example.com and tell me the heading", "open Files and go to Downloads". While the agent controls the desktop a bar appears at the top of the screen. Typing in the bar steers the task, moving the mouse or pressing a key takes control back, Stop ends it and removes the bar.

## What gets installed

| Part | What | Version |
|---|---|---|
| Agent | Hermes Agent, with one patch (below) | `3158e07`, v1.0.4 |
| Engine | [Tandem.cpp](https://github.com/ewhacc/tandem.cpp), a llama.cpp fork that keeps a mixture-of-experts model's experts in RAM | v0.7.2, built locally |
| Models | Your choice. Tested: Qwen3.8 27B, Qwen4 35B-A3B, GLM-5.3-Flash, Inkling 2 Mini, Muse Glimmer 30B | GGUF from Hugging Face |
| Memory | Project Brain: Markdown notes in an Obsidian-style vault, searched with SQLite FTS5 | in `overlay/` |
| Browser | Playwright MCP | 0.0.87 |
| Desktop | [DeskDive](https://github.com/lymvista/DeskDive) as an MCP server, with three patches proposed upstream ([#95](https://github.com/lymvista/DeskDive/pull/95), [#102](https://github.com/lymvista/DeskDive/issues/102)) | `d9821f9` |
| Spoken replies | Qwen3-TTS, on the CPU. It only speaks; it cannot transcribe | qwen-tts 0.1.1 |
| Voice typing | Whisper (`faster-whisper`), through Hermes's own speech-to-text | Hermes's pin |
| Model advice | [llmfit](https://github.com/AlexsJones/llmfit), run through `uvx` when it is not installed | any 1.1 release |
| Add-ons | Ponytail, Superpowers, Humanizer, Caveman, and the official `advanced-delegation` and `obsidian` plugins | pinned in `pins.json` |

Every upstream is pinned to a commit in `pins.json`. Patches live in `patches/` and each is applied once.

### The Hermes patch

Hermes starts only its own packaged engine and decides every model's launch settings in code. The patch adds two things:

- `local_runtime.engine_binary`: run a locally built engine instead.
- `runtimes/llamacpp/launch-profiles.json`: per-model launch settings as data (window, engine options, image projector). The kit writes this file. A profile applies only while the engine it was measured on is configured.
- `/effort` as a second name for `/reasoning`.

### What was measured

On the test host, one browser task (open a page, click a link, report the heading) took 100 s on Qwen3.8 27B before tuning, 75 s after, and 17 to 21 s on Qwen4 35B-A3B at low reasoning. The tools took about a second of each run; the model took the rest. That is why the installer prefers Qwen4 on hardware that can run it and sets it to think briefly. `overlay/checks/speed/` has the scripts.

### Speed verdicts

Before a download only the file size is known, so the verdict is coarse: *fits on the GPU*, *runs with part on the CPU*, *larger than memory*, or *does not fit*. `profiles/` holds settings measured on real hardware; on a matching machine they are used as they are. On any other machine the kit writes an estimate, marks it as one, and `kit doctor` lists it until it has been checked.

## What has been tested, and what has not

Tested on one host (Ryzen 9 9950X, 60 GiB RAM, RTX 4000 Ada 20 GiB, Ubuntu 24.04, X11):

- 31 unit tests: `python3 -m unittest discover -s tests`.
- A full `--dry-run` with default answers, through both the dialog and the plain prompts.
- `kit models verify`: all seven catalogue models match Hugging Face by repository, file path and byte size.
- `kit doctor` against the hand-built install this kit was extracted from: 22 pass, 0 fail, 1 warning (its engine binary lives outside the install folder).
- The model, key and role stages run for real in a scratch folder, linking existing files. The launch profile they wrote equals the hand-built one.
- Every patch applies to a clean checkout at its pinned commit.

Not tested:

- **A complete install on a clean machine.** The clone, build and download steps have only been dry-run. Expect to fix something the first time.
- Any GPU other than the RTX 4000 Ada, any AMD or Intel GPU, CPU-only, Wayland, macOS, Windows.
- The spoken-replies stage and the add-ons stage as the kit runs them (they were done by hand on the test host).
- The voice-typing stage. It calls Hermes's own installer for its speech-to-text package and has not been run.
- Suggested Hugging Face models: the kit checks that they fit and have a chat template, not that they call tools well.

## Layout

```
install.sh          entry point
kit.sh              the `kit` command
kit/                the installer (Python, standard library only)
pins.json           every upstream version
catalog/models.json tested models
profiles/           measured launch settings, one file per hardware
patches/            hermes-agent, tandem.cpp, deskdive
overlay/            launchers, plugins, skills and checks copied into the install
tests/              unit tests
docs/               answers file example
CONTRIBUTING.md     how to test on other hardware and platforms
```

Third-party code is fetched from its own repository at install time and keeps its own licence. Model weights are downloaded from their publishers and keep theirs; two catalogue entries are labelled by their publisher as uncensored and are never selected by default.
