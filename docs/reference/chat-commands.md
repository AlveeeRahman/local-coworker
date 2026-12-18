# In the chat, and the other commands

## Commands in the chat

Typed in `coworker`. These are Hermes Agent's own commands; the ones below are those local-coworker's docs rely on. Hermes's `/help` lists the rest.

| Command | Does |
|---|---|
| `/model` | Switch between models. On one GPU, one local model is loaded at a time, so switching loads the new one |
| `/effort LEVEL` | How hard the model thinks: `none`, `low`, `medium`, `high`. Add `--global` to keep it beyond this chat. Another name for Hermes's `/reasoning`, added by this project's patch |
| `/reasoning LEVEL` | The same as `/effort` |
| `/voice on` | Turn on voice typing, when it is installed |
| `/goal TEXT` | Keep working toward a goal, described as what done looks like, for up to eight turns (the kit sets `goals.max_turns: 8`) |
| `/pwf` | Start a plan kept in files, when the `planning-with-files` plugin is on |
| `/ponytail`, `/ponytail-review`, `/ponytail-audit`, `/ponytail-debt`, `/ponytail-gain`, `/ponytail-help`, `/ponytail-task-to-pr` | Ponytail's mode and skills, with the add-ons installed. See [Every skill](skills.md#ponytail) |
| `/caveman` | The terse Caveman voice, until "stop caveman" or "normal mode" |
| `/delegation` | Switch how helper agents are routed (the `advanced-delegation` plugin) |

Browser and desktop jobs need no command: ask in plain words.

## The commands in `~/.local/bin`

| Command | Does |
|---|---|
| `coworker` | Opens the chat. With arguments, runs Hermes Agent's own command line for this install, such as `coworker gateway restart --detach` |
| `hermes-coworker` | The same as `coworker` |
| `hermes-loop TASK.md CHECK [ARG ...]` | Runs the engineering loop unattended until `CHECK` passes, up to three passes. See [Skills](../guides/skills.md#the-engineering-loop-from-the-terminal) |
| `hermes-brain path`, `search TEXT`, `remember TITLE TEXT` | The current project's notes. See [Project memory](../guides/project-memory.md#from-the-terminal) |
| `kit` | Installs, checks and maintains the install. See [kit commands](kit-commands.md) |

`coworker` finds its install from its own location, so the install folder can be moved. It sets `HERMES_HOME` to that folder and `OBSIDIAN_VAULT_PATH` to its `ObsidianVault` unless they are already set.

## Hermes commands these docs use

Run through `coworker`, so they act on this install:

| Command | Does |
|---|---|
| `coworker gateway restart --detach` | Restart the background process, to load a newly added tool or plugin, or new launch settings |
| `coworker model` | Choose a model and provider, cloud ones included |
| `coworker skills list` | The skills Hermes can see |
| `coworker setup telemetry` | Change the answer to Hermes's usage-statistics question (the installer answers no) |
| `coworker import-agent` | Bring a Claude Code, Codex or Cursor setup across (the `agent-importers` plugin, installed with the add-ons) |

Everything else is in [Hermes Agent's documentation](https://github.com/NousResearch/hermes-agent).
