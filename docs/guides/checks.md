# Checking and measuring

Ways to check that an install works and to measure how fast it is. The first two are for everyone; the scripts in `checks/` are for testing changes and comparing settings.

## Check the install

```bash
local-coworker doctor          # every piece, with the command that fixes each problem
local-coworker doctor --live   # also loads the default model and asks it to answer
local-coworker hardware           # what Local Coworker sees on this machine: GPU, memory, disk, display, tools, browsers
local-coworker hardware --json    # the same, as JSON
local-coworker dependencies            # the programs Local Coworker needs, and which are missing
local-coworker list            # what Local Coworker installed, and which model has which role
```

What `local-coworker doctor` checks, in order:

| Area | Checks |
|---|---|
| Agent | Hermes is installed, on the pinned commit, with both patches applied; `config.yaml` can be read |
| Engine | The Tandem binary exists and is inside the install folder; the running model server is that engine; the launch profiles match its build |
| Models | Every model file is present; each model has a launch profile, and which are still estimates; each image projector is present; a default model is set |
| Memory | Project memory answers |
| Browser and desktop | The Playwright and DeskDive tools answer; `wmctrl` is present; the session is X11; a model that reads images is installed |
| Skills and plugins | The skill packs are installed; the extra plugins are installed and enabled; no two skills share a name |
| Voice | The speech engine is installed and has a voice clip; voice typing is installed and enabled |
| Your setup | `.env` is readable only by you; `local-coworker` is on your `PATH` |
| With `--live` | The default model loads and answers |

## Measure speed

`checks/speed/` in the install folder holds the scripts behind the speed figures in these docs. Run one at a time, with nothing else using the GPU, and run a configuration several times before comparing: single runs differ by a few seconds.

```bash
cd ~/coworker/checks/speed

# A browser task through Hermes (Playwright): a label, then any Hermes options.
./browser-task.sh qwen4-low -m Qwen4-35B-A3B-UD-IQ4_XS --reasoning low
python3 steps.py 2          # per-call timing of the last two sessions

# A desktop task with no Hermes in the loop, on a throwaway X display.
Xvfb :98 -screen 0 1280x800x24 -nolisten tcp &
python3 deskbench.py --model Qwen4-35B-A3B-UD-IQ4_XS --effort low --out results/q4.json
python3 deskbench.py --model Qwen3.8-27B-UD-Q4_K_M --effort low --mode separate --out results/q27-separate.json
kill %1

# The DeskDive binary and its bar, with no model at all.
Xvfb :97 -screen 0 1280x800x24 -nolisten tcp &
python3 deskdive-live.py ../../tools/deskdive/deskdive :97 --hud auto
kill %1
```

| Script | Measures |
|---|---|
| `browser-task.sh` | Open a page, follow a link, report the heading, through Hermes and Playwright |
| `steps.py` | Time per model call and per tool call, read from Hermes's session database |
| `deskbench.py` | A small form task on a virtual display, with act-and-look combined (`--mode` combined) or separate |
| `deskdive-live.py` | DeskDive and its bar alone, to separate the tool's own speed from the model's |

!!! warning "Use a throwaway display"
    The desktop scripts drive whatever display they are given. Run them on a virtual display such as `Xvfb`, never on the desktop you are using.

## What Hermes finds in an install

`hermes-check.py` asks Hermes itself: does it start, which settings, plugins, skills, commands, models and chats does it see, and is its update lock in place. It changes nothing and prints one line of JSON. Updates run it before and after ([how](../about/hermes-updates.md#what-local-coworker-update-does)), and `local-coworker doctor` uses it for the row *every skill and plugin command can be typed*.

## Check that a model reads images

```bash
python3 ~/coworker/checks/vision-check.py                                  # the default model
python3 ~/coworker/checks/vision-check.py --model Qwen4-35B-A3B-UD-IQ4_XS
python3 ~/coworker/checks/vision-check.py --model Qwen3.8-27B-UD-Q4_K_M --decode-only
```

Sends two generated pictures to the local model server, compares the answer with what was drawn, and times the model's writing speed. Standard library only.

## Call a tool without a model

```bash
python3 ~/coworker/checks/mcp-call.py --list -- ~/coworker/tools/deskdive/deskdive mcp
python3 ~/coworker/checks/mcp-call.py --call session_status '{}' -- ~/coworker/tools/deskdive/deskdive mcp
```

Calls tools on an MCP server directly, in order on one connection, with `--save-images DIR` to keep screenshots. It separates "the tool works" from "the model used it well".

## Watch the engineering loop fix something

`checks/frontend/` is a tiny web page whose Increment button subtracts, on purpose, with a test that fails because of it:

```bash
scratch=$(mktemp -d)
cp ~/coworker/checks/frontend/* "$scratch/"
cd "$scratch" && git init -q && git add .
hermes-loop TASK.md npm test
```

`hermes-loop` runs the test (it fails), lets the agent work, and runs it again, stopping when it passes or after three passes. The agent is told not to change the test.

## Measure a launch profile for your hardware

On hardware Local Coworker has not seen, large models start with estimated settings. [Contributing](../about/contributing.md#contributing-a-launch-profile) describes how to measure a window that works and send it back, so the next person with the same GPU gets measured settings.
