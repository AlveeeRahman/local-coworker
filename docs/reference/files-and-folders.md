# Files and folders

## The install folder

Everything is in one folder, `~/coworker` unless you chose another. The **Yours** column says what `local-coworker uninstall` keeps; everything else is removed by it and comes back with a new install.

| Path | What | Yours |
|---|---|---|
| `config.yaml` | Hermes's settings. Local Coworker changes only the keys it needs and leaves the rest | Yes |
| `SOUL.md` | The agent's standing instructions. Local Coworker adds a "Local coworker mode" section and updates it as long as you leave it unedited. It rewrites the "Which skill for which job" section between its markers | Yes |
| `.env` | API keys and tokens, mode 600 | Yes |
| `ObsidianVault/` | Your notes. `Projects/` holds [project memory](../guides/project-memory.md), with the record of each chat in `Sessions/` | Yes |
| `skills/` | Skills: Local Coworker's own, the skill packs (in `skills/upstream/`), and yours | Yes |
| `plugins/` | Hermes plugins: Project Brain, `/read` and `/doctor`, desktop control, the add-ons and extra plugins | Yes |
| `skins/` | Looks for the chat: `local-coworker.yaml`, and yours | Yes |
| `voice-dictionary.txt` | Your word list for voice typing | Yes |
| `project-brain-exclude.txt` | Topics kept out of project memory, if you create it | Yes |
| `models/speech/voices/` | The voice you recorded for Qwen3-TTS | Yes |
| `models/` | Model files. Files Local Coworker downloaded are removed; files you put there yourself stay; linked files lose only the link | Partly |
| `install-state.json` | What Local Coworker installed, with the versions it was installed with | Kept, so a new install can pick up where it was |
| `hermes-agent/` | Hermes Agent at the pinned commit, with its two patches | |
| `installs/` | Hermes's Python environments | |
| `engine/` | The Tandem source and build | |
| `tools/` | DeskDive, Playwright MCP, the speech and voice-typing environments, and tools Hermes brought | |
| `skill-register.json` | Which skills are in use: a checksum of each one that was installed or saved. Do not edit. Without it no skill is used. An update or refresh keeps a copy in its folder in `backups/`, under `home/` | Yes |
| `runtimes/llamacpp/` | `launch-profiles.json` (written by Local Coworker), `presets.ini` (written by Hermes from it; do not edit), `swarm-table.json` (how much context each worker of a swarm gets; change it with `local-coworker swarm`) | |
| `models/assets/` | Image projectors | |
| `models/documents/` | GLM-OCR, for `/read` | |
| `models/speech/` | The speech and recognition models (except `voices/`) | |
| `raven/` | Raven's settings and chats, if you added it | Yes |
| `bin/` | `coworker`, which starts the agent in this folder, `local-coworker`, a link to the command, and the scripts behind the other commands: `engineering-loop` (`hermes-loop`), `project-brain` (`hermes-brain`), `deskdive-local` and `playwright-local` (start DeskDive and Playwright; both find the screen with `session-display.sh`), `raven-local` (starts Raven), `read-document` (reads a PDF or picture; it starts the model with `local_engine.py`), `qwen3-tts-say.py` (speaks a reply), `nemo-asr.py` (transcribes a recording with Nemotron) and `dictation_text.py` (tidies the transcript and applies your word list) | |
| `checks/` | Scripts that measure speed, check vision and call tools without a model. See [Checking and measuring](../guides/checks.md) | |
| `logs/` | `install.log` (every command Local Coworker ran), `engineering-loops/`, and the trace log in `nemo-relay/` if it is on | |
| `cache/` | Downloads in progress and temporary files | |
| `workspace/playwright-mcp/` | Files the browser tool saved | Yes |
| `workspace/documents/` | The text `/read` got out of your documents | Yes |

Chat history is kept by Hermes in the install folder and is also yours.

!!! warning "Treat the trace log as sensitive"
    With the trace log on (`local-coworker add traces`), `logs/nemo-relay/events.jsonl` records what the agent did, including what it read. It is never uploaded, but it is removed by `local-coworker uninstall` with the rest of `logs/`.

## Outside the install folder

| Path | What |
|---|---|
| `~/.local/bin/local-coworker` | Link to the program. Removed only by `local-coworker uninstall --program` |
| `~/.local/bin/hermes-loop`, `hermes-brain` | Links to `bin/` in the install. Removed by `local-coworker uninstall` if they point at it. Installs made before 1.5 also have `coworker` and `hermes-coworker` |
| `~/.local/share/local-coworker/` | The program, from the one-line install: `versions/<version>/` and a `current` link. Removed by `local-coworker uninstall --program` |
| `~/.config/local-coworker/root` | One line: where the last install is, so the command finds it without `--root` |
| `~/.cache/uv`, `~/.npm` | Download caches of `uv` and `npm`. Left for you to remove |
| Your shell's startup file | One line adding `~/.local/bin` to `PATH`, if it was missing. Added by Hermes's installer; left for you to remove |

## In the repository

For contributors. The layout of the source:

| Path | What |
|---|---|
| `get.sh`, `install.sh` | The one-line installer, and the installer it starts |
| `bin/local-coworker` | The command |
| `config/` | `models.json` (the tested models), `skills.json` (which skill has which job), `versions.json` (every upstream version and checksum), `dependencies.json` (what the machine needs), `hardware/` (measured model settings) |
| `src/local_coworker/` | The program, Python standard library only: `llm/` (models), `install/` (installing, updating, removing; one file per part in `steps/`), `interface/` (the questions), `handlers/` (errors, health checks, reports), `utils/`, `cli.py` |
| `agent/` | What is copied into the agent: `prompts/`, `skills/`, `plugins/`, `skins/`, `scripts/`, `checks/` |
| `patches/` | Changes to Hermes Agent, Tandem.cpp, DeskDive and Ponytail |
| `requirements/` | Hash-locked Python and npm dependency sets |
| `examples/` | An answers file for an install without questions |
| `scripts/` | Release build, container tests, and the generator for the reference pages |
| `tests/` | Unit tests and the interface driver |
| `docs/` | These pages. `mkdocs.yml` and `docs-site/` build them into a site |
