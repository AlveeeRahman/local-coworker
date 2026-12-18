# Components

Every part `kit add` can install, and how to take it out again. Each is one step of the installer: `kit add NAME` runs that step on its own, and running it again is safe, because every step checks what is already there.

| Component | What it installs | Default | Remove with |
|---|---|---|---|
| `hermes` | Hermes Agent at the pinned commit, with the patch, through Hermes's own installer (with `sudo` hidden) | Always | `kit uninstall` |
| `engine` | Tandem.cpp, built from source for this GPU. `--rebuild` builds it again; `--cuda-arch` builds for other GPUs | When it can be built | `kit uninstall` |
| `model` / `models` | Model files, checked against their checksums. `kit add model [ID or LINK ...]` | The recommended ones | `kit remove model ID` |
| `key` / `keys` | API keys, into `.env`. `kit add key [PROVIDER ...]` | None | Edit `.env` |
| `overlay` | The launchers, Project Brain, the four skills of this project, the checks, `SOUL.md`'s "Local coworker mode", the commands in `~/.local/bin`, and the [settings](settings.md#always) every install gets | Always | `kit uninstall` |
| `addons` | Ponytail, Superpowers, Humanizer, Caveman, and Hermes's `advanced-delegation`, `obsidian` and `agent-importers` plugins. See [Workflow add-ons](../guides/add-ons.md) | On | Edit `plugins.enabled` |
| `skills` | Skill packs. `kit add skills [PACK ...]`. See [Skills](../guides/skills.md) | On, all packs | `kit remove skills` |
| `plugins` | Extra plugins. `kit add plugins [NAME ...]`. See [Extra plugins](../guides/plugins.md) | Off | `kit remove plugins [NAME ...]` |
| `browser` | Playwright MCP, from a lock file | On | `kit remove browser` |
| `desktop` | DeskDive, built with its patches, and the desktop-control plugin and skill. See [DeskDive integration](../concepts/deskdive.md) | Off | `kit remove desktop` |
| `voice` | Spoken replies. `--tts qwen3-tts`, `piper` or `kittentts` | Off | `kit remove voice` |
| `listen` | Voice typing. `--asr nemotron` or a Whisper model | Off | Turn off `stt.enabled` in `config.yaml` |
| `traces` | The local trace log. See [Trace log](../guides/trace-log.md) | Off | Delete its two lines from `.env` |
| `roles` | Chooses the default model, the model that reads images and the worker, and sets up worker routes | Always | (follows the models) |
| `service` | Starts Hermes's background process at login | Off | Hermes's own `coworker gateway` commands |

After `kit add browser`, `desktop` or `plugins`, restart the background process: `coworker gateway restart --detach`. Every `kit add` ends by running `kit doctor`, except under `--dry-run`.

`kit remove browser`, `desktop` and `voice` take the part out of the agent's configuration and leave its files in `tools/`, so adding it again needs no new build or download. `kit uninstall` removes them with the rest of the program.

The installer runs the steps in this order: hermes, engine, keys, overlay, addons, skills, plugins, models, browser, desktop, voice, listen, traces, roles, service. Steps for parts you did not choose are skipped.
