# Browser and desktop control: how the two work together

Local Coworker gives the agent two ways to act outside the terminal. They are separate programs with separate jobs, and the agent is told which to use when.

| | Playwright | DeskDive |
|---|---|---|
| What it is | [Playwright MCP](https://github.com/microsoft/playwright-mcp) by Microsoft, version 0.0.87 | [DeskDive](https://github.com/lymvista/DeskDive) by lymvista, built from a pinned commit with three patches |
| What it drives | Its own hidden browser | Your real desktop: mouse, keyboard, windows |
| What the model gets back | The page as text (an accessibility snapshot) | A screenshot |
| Use it for | Reading a page, searching, filling a web form, anything where the content is what matters | Opening an app, showing something on your screen, clicking in a desktop program |
| Needs a model that reads images | No | Yes |

The division is deliberate. Reading a page as text costs a model far less than reading a screenshot of it, and a hidden browser does not take over your screen. So web content goes through Playwright, and DeskDive is kept for things that have to happen where you can see them. The `desktop-control` skill states the rule, and a plugin of the same name keeps the two in step with the chat.

## What was changed in DeskDive, and why

The full account, including the launcher, the Hermes plugin and skill that make DeskDive part of the chat, and how DeskDive's own safety is kept, is [DeskDive integration](concepts/deskdive.md). In short:

DeskDive is used as its author wrote it, plus three patches in `patches/deskdive/`. They were written for this project, proposed upstream ([pull request 95](https://github.com/lymvista/DeskDive/pull/95), [issue 102](https://github.com/lymvista/DeskDive/issues/102)), and ship here whatever happens there. All of DeskDive's own tests pass with them applied (385 on the test host, on a virtual display).

| Patch | What it changes | Why |
|---|---|---|
| `0001-mcp-hud-handoff` | What you type in DeskDive's on-screen bar is handed to the program driving it over MCP, instead of to DeskDive's own planner | The agent you are already talking to stays in charge. A message typed in the bar steers the task underway, the same as a message typed in the chat |
| `0002-model-timeout-env` | The time DeskDive waits for a model is a setting (`DESKDIVE_MODEL_TIMEOUT_SECS`) | A local model loading from disk can take longer than the built-in limit |
| `0003-mcp-host-session` | The driving program can say when its turn is over (`session_finish`); the bar shows that the agent is working; with `--hud auto` the bar is on screen only while the desktop is in use; and `desktop_act` can return a screenshot with its result | Before, typing in the bar left it stuck, it stayed on screen after a stop, and a session left open read the next key press as the user taking over |

The last of those is about speed. `desktop_act` accepts `"observe": true` and returns the screenshot taken after the action in the same reply. Without it the model needs two calls for every step, one to act and one to look, and each call to a local model costs seconds.

## What makes it fast enough to use

Measured on the test host (RTX 4000 Ada), one run each, so treat them as indications:

- **Almost all of the time is the model thinking, not the tools.** In the session database the tools took 0.1 to 0.2 seconds per call.
- **A desktop task** (fill in and submit a small form on a virtual display) took 109 seconds and 12 tool calls on Qwen4 at its default reasoning level, and 16 seconds and 8 calls at low reasoning with act-and-look combined. With low reasoning but separate act and look calls it took 15 seconds and 12 calls: on that run the saving came from the reasoning level, and combining the calls cut their number by a third without making the run faster.
- **A browser task** (open a page, follow a link, report the heading) took 100 seconds on Qwen3.8 27B before tuning and 17 to 25 seconds on Qwen4 at low reasoning once the model was loaded.

So the installer makes Qwen4 at low reasoning the default where the hardware can run it, the skill tells the model to keep its thinking for a desktop step to a sentence or two, and the skill carries a reference of the tools' arguments so the model does not spend a turn looking them up. `overlay/checks/speed/` has the scripts that produced these numbers.

## Staying in control

Desktop control is powerful by design. While it is on, a bar is shown at the top of the screen. Moving the mouse or pressing a key pauses the agent, Stop or Escape twice ends the task, and destructive actions wait for a click on Confirm. It is off unless you choose it, it needs a graphical session and a model that reads images, and it has been tested on X11 only. [SECURITY.md](../SECURITY.md) says what it does not protect against.
