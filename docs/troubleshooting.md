# Troubleshooting

Start with `local-coworker doctor`. It checks the install piece by piece and prints the command that fixes each thing it finds. `local-coworker doctor --live` also loads the default model and asks it to answer.

Each heading below is what you see. If yours is not here, see [Reporting a problem](#reporting-a-problem).

## Installing

### `error: Local Coworker supports Linux for now` or `supports x86_64 for now`

Only Linux on x86_64 is supported today. macOS, Windows and ARM have not been tried. If you want to help test one, open a "Platform report" issue.

### `error: Python 3.9 or newer was not found`, or `git is needed`, or `curl is needed`

Install the named tool with your system's package manager and run the installer again. On Ubuntu: `sudo apt install python3 git curl`. The installer never runs `sudo` itself.

### `the Node.js runtime Hermes ships needs the system library libatomic.so.1`

Run the command the message names (`sudo apt install libatomic1` on Ubuntu or Debian), then run the installer again. Hermes would install this library itself with `sudo`; this installer stops instead, so nothing runs as root without you typing it.

### `... does not match its checksum` or `does not match the pinned checksum`

The file that arrived is not the file that was pinned. Nothing from it was used. Run the command again: a broken download is the usual cause. If it keeps happening for a model, the publisher may have replaced the file; open an issue and name the model.

### `no model was chosen, so the agent would have nothing to run`

None of the tested models fits this machine. The message lists three ways forward: ask `local-coworker models llmfit` or `local-coworker models suggest` for models that fit, give a Hugging Face link, or choose "Cloud models only" and give an API key.

### The Tandem engine is shown as unavailable

Tandem is built from source and needs an NVIDIA GPU, `cmake`, `gcc` and the CUDA toolkit (`nvcc`). Without them the installer uses Hermes's own engine, and models that need Tandem are greyed out. `local-coworker hardware` shows what was found.

### The install stopped half way

Run the same command again. Every step checks what is already there and continues from it; large downloads resume. The message names the step that stopped, and `logs/install.log` in the install folder has every command that ran.

### `no terminal to ask questions on`

The installer was started without a terminal (from a script, or over a connection with no TTY). Use `--yes` for the defaults or `--answers FILE`; `examples/answers.json` shows the format.

### The full-screen interface looks wrong

Use `--ui plain` for numbered prompts or `--ui dialog` for boxes. A terminal smaller than 72 columns by 20 rows is refused with this advice.

## After installing

### `local-coworker: command not found`

`~/.local/bin` is not on your `PATH`. Open a new terminal first. If that does not help, add `export PATH="$HOME/.local/bin:$PATH"` to your shell's startup file, or run `<install folder>/bin/local-coworker` directly.

### The first answer takes a minute, later ones are fast

The model is being loaded into memory. One model is held at a time, so switching models with `/model` loads again. On the test host a browser task took 17 to 25 seconds once the model was loaded and 33 to 84 seconds when it had to load first.

### The agent answers slowly all the time

Check which model is the default (`local-coworker default`) and how hard it is set to think. `local-coworker default <id> --effort low` or `/effort low` in the chat makes it think briefly. A model that does not fit on the GPU runs partly on the CPU and is several times slower; `local-coworker models catalog` shows the verdict for each.

### The agent forgets the start of a long session, or a model will not load after I raised its context window

`local-coworker profiles` prints the window each model has. A larger one is set with `local-coworker profiles --context 131072` (every model) or `local-coworker profiles --model ID --context 131072` (one model), followed by `local-coworker gateway restart --detach`. The window's cache has to fit in GPU memory beside the model: if a model stops loading or becomes much slower after a change, go back with `local-coworker profiles --context auto`. Do not edit `runtimes/llamacpp/presets.ini` by hand; Hermes rewrites that file from the launch profiles every time it starts, so a change made there is lost.

### `local-coworker doctor` says Hermes is not on the pinned commit

Something moved Hermes to another version than the one Local Coworker was tested with, for example a git command in its folder. `local-coworker restore-hermes` puts it back and applies the patches again. It makes a backup first.

### The chat says that tools are off for a model

The model test asked that model to call a tool, five times with the same question, and it never did. The message and `local-coworker doctor` name the model and the question. A good model can fail this now and then, so if you know better, turn them on and restart:

```bash
local-coworker profiles --model ID --tools on      # or off; auto goes back to what the test said
local-coworker gateway restart --detach
```

Your choice stays, whatever a later test says. `local-coworker doctor --models ID` tests the model again.

### The browser or desktop tools are missing in the chat

After `local-coworker add browser` or `local-coworker add desktop`, restart the background process: `local-coworker gateway restart --detach`. If they are still missing, the selected model cannot call tools (or, for the desktop, cannot read images): choose another with `/model`.

### A search site shows a robot check or an empty page

The browser is running hidden, which many sites turn away. That happens when there was no screen when it started. `cat ~/coworker/tools/playwright-mcp/mode` shows a fixed choice, if there is one; write `visible` there and restart the background process.

### Several agents run out of context, and compacting does not help

The agents share one window. `local-coworker doctor` then says "one window shared by all agents". `local-coworker profiles` followed by `local-coworker gateway restart --detach` gives each its own. The cause in older installs was a launch profile for another engine version, which Hermes skips.

### A worker hangs, and the log says `Compute error`

The graphics card is full. `logs/llama-server.log` then shows `cudaMalloc failed: out of memory`. Close other programs that use the card, or give the worker a smaller window: `local-coworker profiles --model ID --context 200000`, followed by `local-coworker gateway restart --detach`. `local-coworker doctor --models` shows how much memory is left when it is tight.

### Desktop control does nothing, or the bar stays on screen

Desktop control needs a graphical session (X11 was tested, Wayland was not) and a model that reads images. To take control back at any time, move the mouse or press a key; press Stop or Escape twice to end it. `local-coworker doctor` checks the pieces.

### Voice typing hears nothing

`local-coworker add listen` warns when no recording tool is found. On Ubuntu: `sudo apt install libportaudio2`, then check that your microphone works in another program. Words it gets wrong can be corrected in `voice-dictionary.txt` (`heard => written`, one per line).

### A skill from a pack does not show up

`local-coworker skills list` shows what Hermes sees. `local-coworker add skills` installs the packs again without touching ones that are already there. If you already had a skill of the same name, the pack's copy was left out on purpose and the message says where yours is.

## Updating and removing

See [lifecycle.md](lifecycle.md).

## Reporting a problem

1. Run `local-coworker report`. It prints Local Coworker version, the hardware class, what is installed, what the checks found and the end of the install log, with your home folder, account name, machine name and anything shaped like a key replaced.
2. Read it. Only you know what else in it is private.
3. Open a bug report at https://github.com/AlveeeRahman/local-coworker/issues and paste it in, with the exact command you ran and what you expected.

For anything that could be misused (a way to run code, read a key, or write outside the install folder), do not open a public issue. Report it privately as [SECURITY.md](../SECURITY.md) describes.
