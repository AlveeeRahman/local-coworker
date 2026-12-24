# In the chat, and the other commands

## Commands in the chat

Typed in the chat. A bare `/` lists the commands used most, and your most-used skills. Typing on searches all of them, so `/pl` finds `/plan` and `/playwright`. `/help` lists everything. Which commands the bare `/` shows is [`display.slash_menu`](settings.md#always).

`@` lists the files and folders of the folder you started in; typing on searches them. A name with spaces is put in quotes for you: ``@file:`My Papers/budget.txt` ``.

When the selected model cannot call tools or read images, the commands that need it are left out and the model is not offered those tools.

| Command | Does |
|---|---|
| `/model` | Switch between models. On one GPU, one local model is loaded at a time, so switching loads the new one |
| `/compact` | Shorten the conversation now. `/compact here 3` keeps the last three turns as they are; `--preview` only shows what would happen. A chat too short to get smaller stays as it is, and the answer says so. Hermes's own name for it is `/compress` |
| `/context` | How full the context window is, and with what |
| `/brain`, `/vault`, `/obsidian` | Your notes: continue the last chat, save, search, open. See [Project memory](../guides/project-memory.md#in-the-chat) |
| `/read FILE [question]` | Read a PDF, PNG or JPEG with GLM-OCR on the graphics card, then answer the question or sum it up. `--pages 3-7,12` reads some pages; `--as table` or `--as formula` reads a picture that is only that. The text is kept in `workspace/documents/` |
| `/playwright WHAT TO DO` | A web page or web search, in the agent's own browser |
| `/deskdive WHAT TO DO` | Your own screen: apps, windows and your own browser |
| `/skills pending` | Drafts of skills that wait for you, and skills that are not in use. `/skills save ID` shows one in full and asks Y or N, `/skills show ID` only shows it, `/skills reject ID` throws it away. See [Your own skills](../guides/skills.md#your-own-skills) |
| `/doctor` | Check the install. `/doctor models` [tests every model](../guides/context-window.md#test-it-on-your-machine) at its context window |
| `/effort LEVEL` | How hard the model thinks: `none`, `low`, `medium`, `high`. Add `--global` to keep it beyond this chat. Another name for Hermes's `/reasoning`, added by this project's patch |
| `/reasoning LEVEL` | The same as `/effort` |
| `/voice on` | Turn on voice typing, when it is installed |
| `/goal TEXT` | Keep working toward a goal, described as what done looks like, for up to eight turns (Local Coworker sets `goals.max_turns: 8`) |
| `/ponytail`, `/ponytail-review`, `/ponytail-audit`, `/ponytail-debt`, `/ponytail-gain`, `/ponytail-help`, `/ponytail-task-to-pr` | Ponytail's mode, for this chat only until `/ponytail off`, and its skills, with the add-ons installed. See [Every skill](skills.md#ponytail) |
| `/caveman` | The terse Caveman voice, until "stop caveman" or "normal mode" |
| `/delegation` | Switch how helper agents are routed (the `advanced-delegation` plugin) |

Browser and desktop jobs also work without a command: ask in plain words.

Every skill is a command too: `/` and its name, such as `/humanizer`. When a skill has the name of a built-in command, the skill gets `-skill` behind it: `/obsidian` opens your notes, `/obsidian-skill` loads the skill. `local-coworker doctor` checks that every skill and plugin command is there.

### Commands that are turned off

Hermes has commands for messaging apps, cloud accounts and its own upkeep. These 20 are turned off, which means that they are not listed and do not run when typed:

`/approve`, `/billing`, `/curator`, `/deny`, `/fast`, `/footer`, `/handoff`, `/kanban`, `/login`, `/moa`, `/mute`, `/pet`, `/platforms`, `/restart`, `/sethome`, `/start`, `/topic`, `/update`, `/wake`, `/whoami`

One setting holds the list, so it can be undone:

```bash
local-coworker config set slash_commands.disabled '[]'                       # all of them back on
local-coworker config set slash_commands.disabled '["update", "billing"]'    # only these two off
```

Start a new chat afterwards. An update of Local Coworker leaves your list alone.

The question before a risky command works as before: pick an answer in the window. In a messaging app, tap its buttons, or reply `approve`, `approve session`, `approve always` or `deny` without the slash. To restart the background process use `local-coworker gateway restart --detach` in a terminal.

## The commands in `~/.local/bin`

| Command | Does |
|---|---|
| `local-coworker` | Opens the chat |
| `local-coworker COMMAND` | Installs, checks, updates and removes. See the [command reference](commands.md) |
| `local-coworker` with any other word | Runs Hermes Agent's own command line for this install, such as `local-coworker gateway restart --detach`. `local-coworker hermes COMMAND` reaches a Hermes command that shares its name with one of ours |
| `hermes-loop TASK.md CHECK [ARG ...]` | Runs the engineering loop unattended until `CHECK` passes, up to three passes. See [Skills](../guides/skills.md#the-engineering-loop-from-the-terminal) |
| `hermes-brain path`, `search TEXT`, `remember TITLE TEXT` | The current project's notes. See [Project memory](../guides/project-memory.md#from-the-terminal) |

`local-coworker` opens the last install made; `HERMES_HOME` picks another one. It sets `HERMES_HOME` to that folder and `OBSIDIAN_VAULT_PATH` to its `ObsidianVault` unless they are already set.

## Hermes commands these docs use

Run through `local-coworker`, so they act on this install:

| Command | Does |
|---|---|
| `local-coworker gateway restart --detach` | Restart the background process, to load a newly added tool or plugin, or new launch settings |
| `local-coworker model` | Choose a model and provider, cloud ones included |
| `local-coworker skills list` | The skills Hermes can see |
| `local-coworker setup telemetry` | Change the answer to Hermes's usage-statistics question (the installer answers no) |

Everything else is in [Hermes Agent's documentation](https://github.com/NousResearch/hermes-agent).
