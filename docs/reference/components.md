# Components

Every part `local-coworker add` can install, and how to take it out again. Each is one step of the installer: `local-coworker add NAME` runs that step on its own, and running it again is safe, because every step checks what is already there.

| Component | What it installs | Default | Remove with |
|---|---|---|---|
| `hermes` | Hermes Agent at the pinned commit, with its two patches, through Hermes's own installer (with `sudo` hidden) | Always | `local-coworker uninstall` |
| `engine` | Tandem.cpp, built from source for this GPU. `--rebuild` builds it again; `--cuda-arch` builds for other GPUs | When it can be built | `local-coworker uninstall` |
| `model` / `models` | Model files, checked against their checksums. `local-coworker add model [ID or LINK ...]` | The recommended ones | `local-coworker remove model ID` |
| `key` / `keys` | API keys, into `.env`. `local-coworker add key [PROVIDER ...]` | None | Edit `.env` |
| `agent-files` | The launchers, Project Brain, the `/read` and `/doctor` commands, the skills of this project, the checks, `SOUL.md`'s "Local coworker mode", the commands in `~/.local/bin`, and the [settings](settings.md#always) every install gets | Always | `local-coworker uninstall` |
| `addons` | Ponytail, Superpowers, Humanizer, Caveman, and Hermes's `advanced-delegation` and `obsidian` plugins. See [Workflow add-ons](../guides/add-ons.md) | On | Edit `plugins.enabled` |
| `skills` | Skill packs. `local-coworker add skills [PACK ...]`. See [Skills](../guides/skills.md) | On, all packs | `local-coworker remove skills` |
| `plugins` | Extra plugins. `local-coworker add plugins [NAME ...]`. See [Extra plugins](../guides/plugins.md) | Off | `local-coworker remove plugins [NAME ...]` |
| `browser` | Playwright MCP, from a lock file, and the `playwright` skill. Switches Hermes's own browser tool off | On | `local-coworker remove browser` |
| `desktop` | DeskDive, built with its patches, the desktop-control plugin and the `deskdive` skill. See [DeskDive integration](../concepts/deskdive.md) | On, when there is a screen and a model that reads images | `local-coworker remove desktop` |
| `reader` | GLM-OCR (1.4 GB) for `/read`. Needs `pdftoppm` for PDFs | On with local models | Delete `models/documents/` |
| `raven` | Raven 0.2.10 (1.1 GB), a second chat in front of Hermes. See [Raven](../guides/raven.md) | Off | `local-coworker remove raven` |
| `voice` | Spoken replies. `--tts qwen3-tts`, `piper` or `kittentts` | Off | `local-coworker remove voice` |
| `listen` | Voice typing. `--asr nemotron` or a Whisper model | Off | Turn off `stt.enabled` in `config.yaml` |
| `traces` | The local trace log. See [Trace log](../guides/trace-log.md) | Off | Delete its two lines from `.env` |
| `roles` | Chooses the default model, the model that reads images and the worker, and sets up worker routes | Always | (follows the models) |
| `skill-creator` | The skill that writes new skills, also when you chose no pack that brings it: it is the only way a new one comes in. See [Your own skills](../guides/skills.md#your-own-skills) | Always | `local-coworker uninstall` |
| `swarm` | The table of how much context each worker gets on this machine. See [A swarm](../guides/models.md#a-swarm-how-much-context-each-worker-gets) | Always, when a worker model runs on a graphics card | (follows the worker) |
| `service` | Starts Hermes's background process at login | Off | Hermes's own `local-coworker gateway` commands |

After `local-coworker add browser`, `desktop` or `plugins`, restart the background process: `local-coworker gateway restart --detach`. Every `local-coworker add` ends by running `local-coworker doctor`, except under `--dry-run`.

`local-coworker remove browser`, `desktop` and `voice` take the part out of the agent's configuration and leave its files in `tools/`, so adding it again needs no new build or download. `local-coworker uninstall` removes them with the rest of the program.

The installer runs the steps in this order: hermes, engine, keys, agent-files, addons, skills, skill-creator, plugins, models, browser, desktop, reader, raven, voice, listen, traces, roles, swarm, service. Steps for parts you did not choose are skipped.
