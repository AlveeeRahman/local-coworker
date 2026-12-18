# Settings the kit changes

The kit changes Hermes's `config.yaml` only through a merge: it sets the keys below and leaves every other key as it was. Your own settings survive `kit add`, `kit refresh` and `kit update`. A key marked *only if unset* is filled in once and never overwritten.

## Always

Written by the overlay step of every install.

| Key | Value | Why |
|---|---|---|
| `model.provider` | `llamacpp` | Local models go through Hermes's managed engine |
| `local_runtime.enabled` | `true` | Hermes starts and stops the model server itself |
| `goals.max_turns` | `8` | `/goal` keeps working for up to eight turns |
| `terminal.lifetime_seconds` | `300` | A terminal command may run for five minutes |
| `code_execution.timeout` | `300` | Code the agent runs may take five minutes |
| `code_execution.max_tool_calls` | `50` | At most 50 tool calls from one piece of executed code |
| `plugins.enabled` | adds `project-brain` | Project memory |
| `plugins.entries.project-brain.allow_tool_override` | `false` | The plugin may not replace Hermes's own tools |
| `memory.provider` | `project-brain` | With project memory on (the default) |
| `telemetry.shared_metrics.enabled`, `.send` | `false`, *only if unset* | Answers Hermes's "Help improve Hermes?" question with no. `coworker setup telemetry` changes it |

## Models and engine

| Key | Value | Set by |
|---|---|---|
| `local_runtime.engine_binary`, `engine_backend`, `engine_tag` | The built Tandem `llama-server`, `cuda`, its build number | `kit add engine` (Tandem only) |
| `model.default` | The default model | The installer, `kit default`, `kit add model`, `kit remove model` |
| `agent.reasoning_overrides.<model>` | The reasoning level for that model | The catalogue's tested level (`low` for Qwen4 35B-A3B and GLM-5.3-Flash), or `kit default --effort` |
| `delegation.backend` | `model_map` | When a worker model is installed |
| `delegation.max_concurrent_children`, `oneshot_max_children` | `5` | Up to five parallel workers |
| `delegation.backends.model_map` | Routes `swarm` (the worker), `base` (the default) and one per other model | When a worker model is installed |

Launch settings (window, GPU layers, expert cache, projector) are not in `config.yaml`: the kit writes them to `runtimes/llamacpp/launch-profiles.json`, and Hermes turns that into `presets.ini` each time it starts.

## Tools

| Key | Value | Set by |
|---|---|---|
| `mcp_servers.playwright` | Playwright MCP, headless and isolated, saving files to `workspace/playwright-mcp/` | `kit add browser`; `kit remove browser` deletes it |
| `mcp_servers.deskdive` | `bin/deskdive-local mcp`, with the display passed through | `kit add desktop`; `kit remove desktop` deletes it |
| `plugins.enabled` | adds `desktop-control` | `kit add desktop` |
| `plugins.entries.desktop-control.allow_gateway_injection` | `true` | Lets the plugin put a bar command into the chat |
| `plugins.enabled` | adds `ponytail`, `superpowers`, `advanced-delegation`, `obsidian`, `agent-importers` | `kit add addons` |
| `plugins.entries.ponytail.allow_tool_override`, `superpowers...` | `false` | The add-ons may not replace Hermes's own tools |

## Voice

| Key | Value | Set by |
|---|---|---|
| `tts.provider` | `qwen3-tts`, `piper` or `kittentts` | `kit add voice` |
| `tts.providers.qwen3-tts` | The command that speaks a reply, with a 900-second limit | `kit add voice` with Qwen3-TTS |
| `stt.enabled`, `stt.provider` | `true`, and `nemotron` or `local` (Whisper) | `kit add listen` |
| `stt.providers.nemotron` | The command that transcribes a recording, with a 120-second limit | `kit add listen` with Nemotron |
| `stt.local.model` | `base`, `small`, `medium` or `large-v3-turbo` | `kit add listen` with Whisper |

`kit remove voice` deletes the Qwen3-TTS entry and sets `tts.provider` back to Hermes's default, `edge`.

## Extra plugins

| Plugin | Keys |
|---|---|
| `hermes-lcm` | `context.engine: lcm` |
| `bubblewrap` | `terminal.backend: bubblewrap`, and 2 GB of memory per sandboxed process |
| `hermes-security` | `HERMES_SECURITY_DEPENDENCY_CHECK=off` in `.env` |

`kit remove plugins` undoes these.

## In `.env`

| Variable | Written by |
|---|---|
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `HF_TOKEN` | `kit add key` |
| `HERMES_NEMO_RELAY_PLUGINS_TOML`, `OTEL_SDK_DISABLED=true` | `kit add traces` |
| `HERMES_SECURITY_DEPENDENCY_CHECK=off` | `kit add plugins hermes-security` |

## Other files

| File | Written by | Yours to edit |
|---|---|---|
| `SOUL.md` | The overlay step adds a "Local coworker mode" section once; the skill map section is rewritten when packs or plugins change | Yes, outside the skill map |
| `bin/.launch-skills` | The skills loaded at the start of every chat: `engineering-loop`, `obsidian`, `project-brain`, `agent-reach`, and `desktop-control` when the browser or desktop control is installed | Yes: skills you add to the comma-separated list are kept |
| `relay-plugins.toml` | `kit add traces` | No |
| `voice-dictionary.txt` | Created once by `kit add listen` | Yes |
