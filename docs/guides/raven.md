# Raven

[Raven](https://github.com/EverMind-AI/Raven) is a second chat you can put in front of Hermes. Raven talks with you and plans; Hermes does the work underneath, with its skills, tools, notes and small workers. Both use the same local model.

It is optional and off by default, for three reasons:

- Raven 0.2.10 calls itself alpha software.
- It is slower. In a test on an RTX 4000 Ada, finding one line in a 2,400-line file took 77 seconds in Hermes and 127 seconds through Raven, with the same answer.
- `/read`, `/brain`, `/playwright` and the other commands of this project belong to Hermes's chat. In Raven, ask in words, and Raven passes the job on.

## Add it

```bash
local-coworker add raven   # about 1.1 GB of Python packages
local-coworker raven       # open it
```

To ask one question without the chat screen: `local-coworker raven agent -m "..."`.

## Choose which chat opens

```bash
local-coworker default-chat raven      # `local-coworker` opens Raven
local-coworker default-chat hermes     # and back
```

Either way, `local-coworker --tui` opens Hermes and `local-coworker raven` opens Raven.

## What Local Coworker sets up

`bin/raven-local` starts Hermes's background process and the model server, then Raven. On every start it writes the server's address and key, the model's context window and the way to Hermes into `raven/config.json`. The first time, it also sets the values below. Change them there, and they stay.

| Setting | Value | Why |
|---|---|---|
| `skillForge.router.hub.enabled` | `false` | On, which is Raven's own default, it sends the text of your messages to an online skill catalogue |
| `agents.defaults.compaction.enabled` | `true` | Long chats are shortened instead of stopping |
| `agents.defaults.taskBoard.enabled` | `false` | It costs another model call after every turn, and local models rarely fill it in correctly |
| `llmCallTimeout`, `llmFirstByteTimeout`, `streamIdleTimeout` | 2 hours, 30 minutes, 30 minutes | Raven's own limits are for cloud models |
| `agents.defaults.maxConcurrentSubagents` | `2` | One graphics card |
| `memory.backend` | none | Raven's memory service is a separate program |

Raven's update check is off: Local Coworker pins its version, and `local-coworker update` moves it.

## Dangerous commands

Hermes stops at a command that could do damage, such as deleting a folder. What happens then depends on `approvals.mode` in `config.yaml`:

- `smart`, Hermes's default: the model judges the command first. One it finds harmless runs without a question; you are asked about the rest.
- `manual`: you are asked every time.

Raven answers such questions itself, always with yes, and shows them to nobody. Local Coworker marks each one as a question only a person may answer, which makes Raven refuse. So whatever Hermes would ask you about is refused when it comes through Raven, and what `smart` lets pass runs. For the strictest setting run `local-coworker config set approvals.mode manual`. To allow a refused command, run it from Hermes's own chat, where you see the question.

Raven also has a shell tool of its own, with its own rules: see `permissions` in Raven's documentation.

## Take it out

```bash
local-coworker remove raven     # keeps its chats and settings in raven/
```
