# First steps

## Open the chat

```bash
local-coworker
```

This opens Hermes Agent's terminal interface with your local setup. If the shell says `local-coworker: command not found`, open a new terminal; if that does not help, see [Troubleshooting](../troubleshooting.md#local-coworker-command-not-found).

!!! note "The first answer is slow"
    The first message loads the model into memory, which can take a minute. Later answers are much faster. One model is held at a time, so switching models loads again.

## Try a first task

Requests are ordinary messages. A few to start with:

| Try | Uses |
|---|---|
| `Summarise the README in this folder` | Reading files |
| `Open example.com and tell me the heading` | The browser |
| `Open Files and go to Downloads` | Screen control, with DeskDive |
| `Remember that we chose SQLite for the cache, because it needs no server` | Project memory |
| `Find three recent papers on speculative decoding and check their claims` | The research and fact-checking skills |

Start `local-coworker` in the folder of the project you are working on. Project memory and the coding skills use the working folder to know which project you mean.

## Commands in the chat

| Command | Does |
|---|---|
| `/model` | Switch between installed models |
| `/effort low` | How hard the model thinks: `none`, `low`, `medium`, `high`. Add `--global` to keep it |
| `/voice on` | Voice typing, when it is installed |
| `/goal <what done looks like>` | Keep working toward a goal for up to eight turns |

More, including Hermes's own commands: [In the chat](../reference/chat-commands.md).

## Check the install

```bash
local-coworker doctor          # what works, what does not, and the command that fixes each
local-coworker doctor --live   # also loads the default model and asks it to answer
local-coworker list            # what Local Coworker installed
```

`local-coworker doctor` is the first thing to run when something seems wrong. Every problem it reports comes with the command that fixes it.

## Choose the default model and how hard it thinks

```bash
local-coworker default                          # show the default and the installed models
local-coworker default <model-id> --effort low  # make one the default, thinking briefly
```

The installer already picks a default from what you installed, and sets the tested models that are faster at low reasoning to `low`. See [Models](../guides/models.md#the-default-model-and-reasoning-level).

## The background process

Hermes runs the model server and the tools (browser, desktop, plugins) in a background process. The first request starts it. After you add a tool or plugin with `local-coworker add`, restart it so it loads the new part:

```bash
local-coworker gateway restart --detach
```

To have it start when you log in, choose *Start at login* in the installer or run `local-coworker add service`.

## Where your things are

| What | Where, in the install folder |
|---|---|
| Your notes | `ObsidianVault/` |
| Your keys | `.env`, readable only by you |
| Settings | `config.yaml`, and `SOUL.md` for the agent's standing instructions |
| Your word list for voice typing | `voice-dictionary.txt` |
| The install log | `logs/install.log` |

These stay when you uninstall the program. See [Files and folders](../reference/files-and-folders.md).

## Next

- [Add or change models](../guides/models.md)
- [Browser and desktop control](../guides/browser-and-desktop.md)
- [Set up voice](../guides/voice.md)
- [Keep the install up to date](../lifecycle.md)
