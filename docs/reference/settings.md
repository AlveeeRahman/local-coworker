# Settings Local Coworker changes

Local Coworker changes Hermes's `config.yaml` only through a merge: it sets the keys below and leaves every other key as it was. Your own settings survive `local-coworker add`, `local-coworker refresh` and `local-coworker update`. A key marked *only if unset* is filled in once and never overwritten.

## Always

Written by the `agent-files` step of every install.

| Key | Value | Why |
|---|---|---|
| `model.provider` | `llamacpp` | Local models go through Hermes's managed engine |
| `local_runtime.enabled` | `true` | Hermes starts and stops the model server itself |
| `goals.max_turns` | `8` | `/goal` keeps working for up to eight turns |
| `terminal.lifetime_seconds` | `300` | A terminal command may run for five minutes |
| `code_execution.timeout` | `300` | Code the agent runs may take five minutes |
| `code_execution.max_tool_calls` | `50` | At most 50 tool calls from one piece of executed code |
| `plugins.enabled` | adds `project-brain`, `local-coworker` | Project memory; `/read` and `/doctor` |
| `plugins.entries.project-brain.allow_tool_override` | `false` | The plugin may not replace Hermes's own tools |
| `plugins.entries.project-brain.allow_gateway_injection`, `local-coworker...` | `true` | `/brain continue` and `/read` may send their request to the agent |
| `plugins.entries.local-coworker.granted_capabilities` | `conversation.cards` | `/read` and `/doctor` may print their result in the chat |
| `display.skin` | `local-coworker`, *once, if no other look was chosen* | The name and banner of the chat (`skins/local-coworker.yaml`). `/skin` picks another; `/skin default` is Hermes's own |
| `slash_commands.disabled` | 20 command names, *written once* | These chat commands are not listed and do not run. See [Commands that are turned off](chat-commands.md#commands-that-are-turned-off). What you change afterwards stays |
| `updates.check` | `false` | Hermes does not look for new versions of itself. They come with `local-coworker update` |
| `plugins.auto_update_check_hours`, `plugins.auto_apply` | `0`, `false`, *written once* | Hermes does not update plugins in the background: they are pinned too |
| `display.slash_menu` | A list of command names, *only if unset* | What a bare `/` lists first. An empty list shows everything |
| `compression.on_exhausted` | `keep`, *only if unset* | A conversation that cannot be shortened further is kept. Hermes's own behaviour is `reset`, which empties it |
| `hooks.output_spill.max_chars` | `65000`, *only if unset* | `/read` hands over documents of up to 60,000 characters directly |
| `agent.prompt_style` | `short`, *only if unset* | Each working rule once, and no skill list for workers. `full` is Hermes's own prompt. See [What the model is told](../concepts/prompt.md) |
| `delegation.max_summary_chars` | `8000`, *only if unset* | The longest answer a worker hands back; the rest is kept in a file. Hermes's own limit is 24,000 |
| `delegation.max_iterations` | `60`, *only if unset* | A worker reports back after 60 steps at the latest. Hermes sets no limit |
| `agent.max_turns` | `90`, *once, only if unset* | One request ends after 90 steps (calls to the model) at the latest. Hermes sets no limit. "Go on" continues where it stopped |
| `agent.budget_warning_ratio` | `0.75`, *once, only if unset* | At three quarters of those steps the model is told to finish what it has |
| `delegation.worktree_isolation` | `swarm`, *only if unset* | In a git project, two or more workers each get their own copy of it, and their changes come back at the end. `true` is Hermes's own way (a branch for every worker, nothing comes back by itself); `false` lets all work in the same folder |
| `skills.saved_only` | `true`, *once, only if unset* | Only skills that were installed or that you saved are used, and a new one comes in through `skill-creator`. See [Your own skills](../guides/skills.md#your-own-skills) |
| `skills.write_approval` | `true`, *once, only if unset* | What the agent wants to change in a skill waits for your Y or N: in the chat right away, or later with `/skills pending` and `/skills save ID`. While `skills.saved_only` is on, this is on too, whatever it says here |
| `agent.disabled_toolsets` | adds `connections`, *written once* | Hermes's tool for accounts connected through its hosted gateway is not offered to the model. It can also set up tool servers from the chat; that goes with it. An install that has used it keeps it. Remove the word to have it back. `local-coworker mcp` and `/mcp` set up tool servers as before |
| `memory.provider` | `project-brain` | With project memory on (the default) |
| `telemetry.shared_metrics.enabled`, `.send` | `false`, *only if unset* | Answers Hermes's "Help improve Hermes?" question with no. `local-coworker setup telemetry` changes it |

## Models and engine

| Key | Value | Set by |
|---|---|---|
| `local_runtime.engine_binary`, `engine_backend`, `engine_tag` | The built Tandem `llama-server`, `cuda`, its build number | `local-coworker add engine` (Tandem only) |
| `model.default` | The default model | The installer, `local-coworker default`, `local-coworker add model`, `local-coworker remove model` |
| `agent.reasoning_overrides.<model>` | The reasoning level for that model | The catalogue's tested level (`low` for Qwen4 35B-A3B and GLM-5.3-Flash), or `local-coworker default --effort` |
| `delegation.backend` | `model_map` | When a worker model and the `advanced-delegation` add-on are installed |
| `delegation.provider`, `delegation.model` | `llamacpp`, the worker | When a worker model is installed without that add-on |
| `delegation.max_concurrent_children`, `oneshot_max_children` | `100`, *once, over the earlier 5 and Hermes's own numbers only* | You say in the request how many workers there are. This is only a stop for a model that runs wild; a lower number is a limit |
| `delegation.backends.model_map` | Routes `swarm` (the worker), `base` (the default) and one per other model | When a worker model and the `advanced-delegation` add-on are installed |

Launch settings (window, GPU layers, expert cache, projector) are not in `config.yaml`: Local Coworker writes them to `runtimes/llamacpp/launch-profiles.json`, and Hermes turns that into `presets.ini` each time it starts.

## Tools

| Key | Value | Set by |
|---|---|---|
| `mcp_servers.playwright` | `bin/playwright-local`, with the display passed through, saving files to `workspace/playwright-mcp/` | `local-coworker add browser`; `local-coworker remove browser` deletes it |
| `agent.disabled_toolsets` | adds `browser`, Hermes's own browser tool | `local-coworker add browser`; `local-coworker remove browser` takes it out |
| `agent.disabled_toolsets` | adds `computer_use`, Hermes's own tool for the screen, so that DeskDive is the only one | `local-coworker add desktop`; `local-coworker remove desktop` takes it out. On an install made before 1.5 an update adds it once |
| `mcp_servers.deskdive` | `bin/deskdive-local mcp`, with the display passed through | `local-coworker add desktop`; `local-coworker remove desktop` deletes it |
| `plugins.enabled` | adds `desktop-control` | `local-coworker add desktop` |
| `plugins.entries.desktop-control.allow_gateway_injection` | `true` | Lets the plugin put a bar command into the chat |
| `plugins.enabled` | adds `ponytail`, `superpowers`, `advanced-delegation`, `obsidian` | `local-coworker add addons` |
| `plugins.entries.ponytail.allow_tool_override`, `superpowers...` | `false` | The add-ons may not replace Hermes's own tools |
| `plugins.entries.ponytail.chat_text` | `main`, *only if unset* | Where you ask for Ponytail, its rules go to that chat and not to its workers. `off` keeps them out even then |
| `plugins.entries.superpowers.chat_text` | `off`, *only if unset* | Superpowers adds no opening text. Its skills are listed and load as before |

## Voice

| Key | Value | Set by |
|---|---|---|
| `tts.provider` | `qwen3-tts`, `piper` or `kittentts` | `local-coworker add voice` |
| `tts.providers.qwen3-tts` | The command that speaks a reply, with a 900-second limit | `local-coworker add voice` with Qwen3-TTS |
| `stt.enabled`, `stt.provider` | `true`, and `nemotron` or `local` (Whisper) | `local-coworker add listen` |
| `stt.providers.nemotron` | The command that transcribes a recording, with a 120-second limit | `local-coworker add listen` with Nemotron |
| `stt.local.model` | `base`, `small`, `medium` or `large-v3-turbo` | `local-coworker add listen` with Whisper |

`local-coworker remove voice` deletes the Qwen3-TTS entry and sets `tts.provider` back to Hermes's default, `edge`.

## Extra plugins

| Plugin | Keys |
|---|---|
| `bubblewrap` | `terminal.backend: bubblewrap`, and 2 GB of memory per sandboxed process |
| `hermes-security` | `HERMES_SECURITY_DEPENDENCY_CHECK=off` in `.env` |

`local-coworker remove plugins` undoes these.

## In `.env`

| Variable | Written by |
|---|---|
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `HF_TOKEN` | `local-coworker add key` |
| `HERMES_NEMO_RELAY_PLUGINS_TOML`, `OTEL_SDK_DISABLED=true` | `local-coworker add traces` |
| `HERMES_SECURITY_DEPENDENCY_CHECK=off` | `local-coworker add plugins hermes-security` |

## Other files

| File | Written by | Yours to edit |
|---|---|---|
| `SOUL.md` | The `agent-files` step adds a "Local coworker mode" section and updates it only while it is unedited; the skill map section is rewritten when packs or plugins change | Yes, outside the skill map |
| `bin/.launch-skills` | The skills loaded in full at the start of every chat: none, unless you name some. A skill is one line on a list until the model or you load it | Yes: a comma-separated list. Skills you add stay, and one you take out stays out |
| `relay-plugins.toml` | `local-coworker add traces` | No |
| `voice-dictionary.txt` | Created once by `local-coworker add listen` | Yes |
