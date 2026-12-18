# Files and folders

## The install folder

Everything is in one folder, `~/coworker` unless you chose another. The **Yours** column says what `kit uninstall` keeps; everything else is removed by it and comes back with a new install.

| Path | What | Yours |
|---|---|---|
| `config.yaml` | Hermes's settings. The kit changes only the keys it needs and leaves the rest | Yes |
| `SOUL.md` | The agent's standing instructions. The kit adds a "Local coworker mode" section once, and rewrites only the "Which skill for which job" section between its markers | Yes |
| `.env` | API keys and tokens, mode 600 | Yes |
| `ObsidianVault/` | Your notes. `Projects/` holds [project memory](../guides/project-memory.md) | Yes |
| `skills/` | Skills: the kit's own, the skill packs (in `skills/upstream/`), and yours | Yes |
| `plugins/` | Hermes plugins: Project Brain, desktop control, the add-ons and extra plugins | Yes |
| `voice-dictionary.txt` | Your word list for voice typing | Yes |
| `project-brain-exclude.txt` | Topics kept out of project memory, if you create it | Yes |
| `models/speech/voices/` | The voice you recorded for Qwen3-TTS | Yes |
| `models/` | Model files. Files the kit downloaded are removed; files you put there yourself stay; linked files lose only the link | Partly |
| `kit-state.json` | What the kit installed, with the versions it was installed with | Kept, so a new install can pick up where it was |
| `hermes-agent/` | Hermes Agent at the pinned commit, with the patch | |
| `installs/` | Hermes's Python environments | |
| `engine/` | The Tandem source and build | |
| `tools/` | DeskDive, Playwright MCP, the speech and voice-typing environments, and tools Hermes brought | |
| `runtimes/llamacpp/` | `launch-profiles.json` (written by the kit), `presets.ini` (written by Hermes from it; do not edit) | |
| `models/assets/` | Image projectors | |
| `models/speech/` | The speech and recognition models (except `voices/`) | |
| `bin/` | `coworker`, and the scripts behind the other commands: `engineering-loop` (`hermes-loop`), `project-brain` (`hermes-brain`), `deskdive-local` (starts DeskDive), `qwen3-tts-say.py` (speaks a reply), `nemo-asr.py` (transcribes a recording with Nemotron) and `dictation_text.py` (tidies the transcript and applies your word list) | |
| `checks/` | Scripts that measure speed, check vision and call tools without a model. See [Checking and measuring](../guides/checks.md) | |
| `logs/` | `kit.log` (every command the kit ran), `engineering-loops/`, and the trace log in `nemo-relay/` if it is on | |
| `cache/` | Downloads in progress and temporary files | |
| `workspace/playwright-mcp/` | Files the browser tool saved | Yes |

Chat history is kept by Hermes in the install folder and is also yours.

!!! warning "Treat the trace log as sensitive"
    With the trace log on (`kit add traces`), `logs/nemo-relay/events.jsonl` records what the agent did, including what it read. It is never uploaded, but it is removed by `kit uninstall` with the rest of `logs/`.

## Outside the install folder

| Path | What |
|---|---|
| `~/.local/bin/coworker`, `hermes-coworker`, `hermes-loop`, `hermes-brain` | Links to `bin/` in the install. Removed by `kit uninstall` if they point at it |
| `~/.local/bin/kit` | Link to the kit. Removed only by `kit uninstall --kit` |
| `~/.local/share/local-coworker/` | The kit, from the one-line install: `versions/<version>/` and a `current` link. Removed by `kit uninstall --kit` |
| `~/.config/local-coworker/root` | One line: where the last install is, so `kit` finds it without `--root` |
| `~/.cache/uv`, `~/.npm` | Download caches of `uv` and `npm`. Left for you to remove |
| Your shell's startup file | One line adding `~/.local/bin` to `PATH`, if it was missing. Added by Hermes's installer; left for you to remove |

## In the repository

For contributors. The layout of the source:

| Path | What |
|---|---|
| `get.sh`, `install.sh`, `kit.sh` | The one-line installer, the installer, the `kit` command |
| `kit/` | The installer's code, Python standard library only |
| `pins.json` | Every upstream version and checksum |
| `locks/` | Hash-locked Python and npm dependency sets |
| `catalog/` | The model catalogue and the skill map |
| `profiles/` | Launch settings measured on real hardware |
| `patches/` | Patches for Hermes Agent, Tandem.cpp and DeskDive |
| `overlay/` | Launchers, plugins, skills and checks copied into the install |
| `dependencies.json` | What the kit needs from the machine |
| `docs/` | These pages. `mkdocs.yml` and `docs-site/` build them into a site |
| `scripts/` | Release build, container tests, and the generator for the reference pages |
| `tests/` | Unit tests and the interface driver |
