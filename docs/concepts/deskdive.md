# DeskDive: how it was fixed and integrated

[DeskDive](https://github.com/lymvista/DeskDive), by lymvista, controls a Linux desktop: it takes screenshots, moves the mouse, types, and shows a bar (the HUD) at the top of the screen that the person can use to steer or stop it. It is a strong base. It comes with its own "brain", meaning it calls a model itself, and it can also be driven by another program over MCP.

local-coworker uses DeskDive the second way. Hermes Agent is the brain, and DeskDive is its hands and eyes on the desktop. Making that work well needed changes in three places: four patches to DeskDive itself, a launcher that starts it correctly, and a Hermes plugin and skill that connect it to the chat. This page describes all of it.

<span class="applies-to">DeskDive 0.2.0 at commit `d9821f9`, with patches 0001 to 0004</span>

## The problems we started with

Driving DeskDive from a chat agent over MCP, as it was, ran into these problems on the test host:

| Problem | What the person saw |
|---|---|
| A command typed in the bar went to DeskDive's own brain, not to the agent the person was talking to | Typing in the bar started a separate, unrelated task. In a measured run, DeskDive's own prompt driving a local model misclicked for 14 minutes on a task Hermes finished in 5 |
| DeskDive could not tell when the agent's turn had ended. The session stayed "running" | The next key press, even typing the next chat message, counted as the person taking control, so the next request found desktop control paused |
| The bar had no state for "the agent is working on what you typed" | After typing in the bar it looked stuck |
| The bar stayed on screen all the time, and after Stop | A bar sitting over the desktop even when nothing was using it |
| Every step took two calls: act, then look | Each call to a local model costs seconds, so every desktop step cost twice as long as it needed to |
| DeskDive gave its model 60 seconds per command | A local model working through a multi-step task could not finish in time |
| A pause came back as `Action rejected: session is currently paused.` | The model had nothing to act on, and retried |
| The published DeskDive binary needs a newer glibc than Ubuntu 24.04 has | It would not start on the test host |

## The four patches

They are in [`patches/deskdive/`](https://github.com/AlveeeRahman/local-coworker/tree/main/patches/deskdive), applied in order to the pinned commit when DeskDive is built. The first, third and fourth add tests of their own. DeskDive's whole test suite passes with them applied (385 tests on the test host, on a virtual display).

### 0001: the bar hands its command to the agent

`0001-mcp-hud-handoff.patch`. In MCP mode, with handoff turned on, text typed in the bar is **kept for the program driving DeskDive** instead of being sent to DeskDive's own brain:

- `session_status` reports the waiting text as `hud_command`.
- A new tool, `session_take_command`, returns it and clears it.
- DeskDive's own brain is not opened.

The result is that the agent you are already talking to stays in charge. A message typed in the bar steers the task underway, exactly like a message typed in the chat.

### 0002: the model timeout is a setting

`0002-model-timeout-env.patch`. The 60-second limit for one command becomes `DESKDIVE_MODEL_TIMEOUT_SECS`, still 60 by default. This matters only when DeskDive runs its own brain (see [DeskDive's own session](#deskdives-own-session)). The launcher sets 900 seconds there, because a local model at around 15 tokens a second needs longer than a hosted one.

### 0003: a clean turn, a quiet bar, and act-and-look in one call

`0003-mcp-host-session.patch`, the largest of the four:

| Change | Why |
|---|---|
| **`session_finish`**: the driving program says its turn is over. A running session goes back to ready | The person's next key press is no longer mistaken for taking control |
| **`client_busy` and a Working state**: after the agent takes a bar command, the bar shows Working until `session_finish` | The bar no longer looks stuck while the agent works |
| **`--hud auto`**: the bar stays off screen until a tool uses the desktop, and goes away again on Stop. `hud_hidden` reports it | The bar is there only while the desktop is in use |
| **`desktop_act` with `observe`**: `"observe": true` (or capture options such as `{"after_ms": 2000}`) returns the screenshot taken after the action in the same reply | One call per step instead of two |

### 0004: opening a page does not wait for the browser to close

`0004-open-url-wait.patch`. DeskDive opens pages and apps with the system's own opener and waited for it to exit. On GNOME, KDE and the like it exits at once. On a plain window manager `xdg-open` runs the browser itself and stays until the browser closes, so DeskDive waited 60 seconds and reported a failure although the page was open. Now an opener that has not failed after 3 seconds counts as started.

### Upstream

The first three were written for this project and offered back to DeskDive as [pull request 95](https://github.com/lymvista/DeskDive/pull/95) and [issue 102](https://github.com/lymvista/DeskDive/issues/102). DeskDive's maintainer asked to hold them until DeskDive 0.4.0. Whatever happens upstream, they ship with local-coworker. When DeskDive releases a version that includes them, or changes the same code, the pin and the patches here are updated together and tested before they change.

DeskDive 0.4.2 was tested with the patches carried over, and did worse here: text typed in its bar was lost, it has no `session_finish`, `session_resume` is refused after the person took control, and after Stop it stays dead until it is restarted. So Local Coworker stays on 0.2.0.

## How it is built and started

### Building

The installer does this with the rest, and `local-coworker add desktop` does it again:

1. stops if there is no graphical session, and warns on native Wayland, where DeskDive can watch the screen but not click or type;
2. uses the machine's Rust when it is 1.89 or newer, and otherwise fetches Rust 1.98.1, checked against pinned SHA-256 sums, into the install folder for this build only;
3. fetches DeskDive at the pinned commit into `engine/DeskDive`, applies the four patches, and builds it with `cargo build --release --locked`, which works on Ubuntu 24.04's glibc;
4. installs the binary to `tools/deskdive/` with DeskDive's licences and notices;
5. fetches `wmctrl` without root if it is missing, because DeskDive uses it to bring a window to the front and its own checks do not ask for it;
6. registers DeskDive with Hermes as an MCP server named `deskdive`;
7. installs the `desktop-control` plugin and the `deskdive` skill, described below;
8. removes the build's own files and the fetched Rust, about 1.3 GB together.

An install remembers the commit and the patches its DeskDive was built from. `local-coworker update` builds it again when either changed, and keeps the program that worked if the build fails.

`--deskdive-binary PATH` uses a binary you built, and `--deskdive-source DIR` builds from a source tree you prepared.

### The launcher

Hermes starts DeskDive through `bin/deskdive-local mcp` in the install folder. In MCP mode the launcher:

- turns on the bar handoff from patch 0001 (`DESKDIVE_HUD_HANDOFF=1`), so DeskDive's own brain stays closed;
- starts DeskDive with `--hud auto`, when the build supports it;
- finds the display (`DISPLAY`, `XAUTHORITY`), also when Hermes's background process was started without one, for example at login or over SSH;
- puts the bundled `wmctrl` on the path when the system has none.

## The Hermes side: the `desktop-control` plugin

The patches make DeskDive able to work with a host. The `desktop-control` plugin, which ships with local-coworker, makes Hermes that host. It hooks into the start of a chat, each model call, each tool call and its result, and the end of a turn:

| What it does | Why |
|---|---|
| **Delivers bar commands into the chat.** It watches for a command typed in the bar and sends it into the latest local Hermes session, introduced as "The user typed this in the DeskDive bar" | The bar steers the same conversation |
| **Ends the turn for DeskDive.** At the end of a turn that used the desktop, it calls `session_finish` | The bar stops reading Working, and typing the next chat message is not read as a takeover |
| **Resumes after an accidental pause.** A new request from you is taken as the signal to act again, so a session paused by a key press or mouse move is resumed at the start of the turn. A session you stopped on purpose, with Stop or double Escape, stays stopped | Typing a chat message used to pause the next desktop task |
| **Explains pauses.** The bare "session is currently paused" error is replaced with what happened and what to do | The model stops retrying blindly |
| **Keeps the desktop from models that cannot see.** The screenshot tools are refused for a local model without an image projector, with the names of installed models that can read images | A blind model cannot act on a screenshot |

## The Hermes side: the `deskdive` skill

The skill tells the model when and how to use the tools:

- **Which tool.** Web content goes to Playwright (the `playwright` skill), which returns page text from a browser of its own. Only things that must happen on your screen go to DeskDive. Reading a page as text costs a model far less than reading a screenshot of it.
- **Native actions first.** `desktop_act` with a semantic action (`open_url`, `launch_app` by its desktop-file name, `focus_window` by title) needs no pixel hunting.
- **Look before clicking, and act and look in one call.** Every `desktop_act` carries `"observe": true`. Clicks are never chained on an old screenshot.
- **Be quick.** Keep the thinking for a desktop step to a sentence or two. Do not look the tools up: each of the two skills carries an exact argument reference for its tools, so the model does not spend a turn on it.
- **Rules.** Do not type shell commands into a terminal window on screen. Do not close windows you did not open. Stop after the same step fails twice. If you paused or stopped it, stop and say so. Never try to confirm a destructive action, which only a person can do.

The skill is on the list the model sees at the start of every chat, and it loads the skill when a request is about your screen, so a desktop request needs no special command. `/deskdive` asks for it by name. The words "computer use" mean DeskDive as well, typed as `/computer-use` or said in a request: Hermes's own skill of that name hands the job over, and its `computer_use` tool is off while DeskDive is installed. It is left out while the selected model cannot call tools or read images.

## Safety stays DeskDive's

None of this weakens DeskDive's own safety. It belongs to DeskDive and works the same with the patches:

- moving the mouse past a small deadband, or pressing any key, pauses the agent at once;
- Stop, or Escape twice, ends the session and, with `--hud auto`, removes the bar;
- a destructive action waits in Reviewing until a person physically clicks Confirm on screen. No MCP call can clear it, so the model cannot confirm for you.

The plugin's automatic resume applies only to a pause, never to a stop, and only when you send a new request.

## What it achieved

Measured on the test host (RTX 4000 Ada), single runs, so treat them as indications:

- A small form task on a virtual display took **109 seconds and 12 tool calls** on Qwen4 at its default reasoning level, and **16 seconds and 8 calls** at low reasoning with act-and-look combined.
- With low reasoning but separate act and look calls it took 15 seconds and 12 calls. On that run the saving in time came from the reasoning level, and combining the calls cut their number by a third.
- In the session database the tools took 0.1 to 0.2 seconds per call; nearly all the rest was the model thinking.

`checks/speed/` in the install folder has the scripts that produced these numbers, including `deskbench.py` (a desktop task on a throwaway X display, no Hermes in the loop) and `deskdive-live.py` (the DeskDive binary and its bar, with no model at all). See [Checking and measuring](../guides/checks.md).

## DeskDive's own session

`deskdive-local` can also run DeskDive with its own brain, pointed at the local model server, without Hermes:

```bash
cd ~/coworker/bin                       # your install folder's bin/
./deskdive-local                        # a typed session (text only)
./deskdive-local run --prompt "..."     # starting with one command
DESKDIVE_MODEL=<model-id> ./deskdive-local
```

The launcher writes a configuration for the local server's current address on each start and gives the model 900 seconds per command. This mode is **experimental**. Hermes finished the same tasks faster and more reliably, which is why local-coworker uses DeskDive through Hermes.

## Related

- [Browser and desktop control](../guides/browser-and-desktop.md): turning it on and using it.
- [How browser and desktop work together](../desktop-and-browser.md): Playwright and DeskDive side by side.
- [Security model](security.md#desktop-control).
