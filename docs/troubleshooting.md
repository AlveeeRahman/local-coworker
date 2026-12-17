# Troubleshooting

Start with `kit doctor`. It checks the install piece by piece and prints the command that fixes each thing it finds. `kit doctor --live` also loads the default model and asks it to answer.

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

None of the tested models fits this machine. The message lists three ways forward: ask `kit models llmfit` or `kit models suggest` for models that fit, give a Hugging Face link, or choose "Cloud models only" and give an API key.

### The Tandem engine is shown as unavailable

Tandem is built from source and needs an NVIDIA GPU, `cmake`, `gcc` and the CUDA toolkit (`nvcc`). Without them the installer uses Hermes's own engine, and models that need Tandem are greyed out. `kit probe` shows what was found.

### The install stopped half way

Run the same command again. Every stage checks what is already there and continues from it; large downloads resume. The message names the stage that stopped, and `logs/kit.log` in the install folder has every command that ran.

### `no terminal to ask questions on`

The installer was started without a terminal (from a script, or over a connection with no TTY). Use `--yes` for the defaults or `--answers FILE`; `docs/answers.example.json` shows the format.

### The full-screen interface looks wrong

Use `--ui plain` for numbered prompts or `--ui dialog` for boxes. A terminal smaller than 72 columns by 20 rows is refused with this advice.

## After installing

### `coworker: command not found`

`~/.local/bin` is not on your `PATH`. Open a new terminal first. If that does not help, add `export PATH="$HOME/.local/bin:$PATH"` to your shell's startup file, or run `<install folder>/bin/coworker` directly.

### The first answer takes a minute, later ones are fast

The model is being loaded into memory. One model is held at a time, so switching models with `/model` loads again. On the test host a browser task took 17 to 25 seconds once the model was loaded and 33 to 84 seconds when it had to load first.

### The agent answers slowly all the time

Check which model is the default (`kit default`) and how hard it is set to think. `kit default <id> --effort low` or `/effort low` in the chat makes it think briefly. A model that does not fit on the GPU runs partly on the CPU and is several times slower; `kit models catalog` shows the verdict for each.

### The agent forgets the start of a long session, or a model will not load after I raised its context window

`kit profiles` prints the window each model has. A larger one is set with `kit profiles --context 131072` (every model) or `kit profiles --model ID --context 131072` (one model), followed by `coworker gateway restart --detach`. The window's cache has to fit in GPU memory beside the model: if a model stops loading or becomes much slower after a change, go back with `kit profiles --context auto`. Do not edit `runtimes/llamacpp/presets.ini` by hand; Hermes rewrites that file from the launch profiles every time it starts, so a change made there is lost.

### `kit doctor` says Hermes is not on the pinned commit

`hermes update` moved Hermes to a newer version than this kit was tested with. `kit repin` puts it back and re-applies the patch.

### The browser or desktop tools are missing in the chat

After `kit add browser` or `kit add desktop`, restart the background process: `coworker gateway restart --detach`.

### Desktop control does nothing, or the bar stays on screen

Desktop control needs a graphical session (X11 was tested, Wayland was not) and a model that reads images. To take control back at any time, move the mouse or press a key; press Stop or Escape twice to end it. `kit doctor` checks the pieces.

### Voice typing hears nothing

`kit add listen` warns when no recording tool is found. On Ubuntu: `sudo apt install libportaudio2`, then check that your microphone works in another program. Words it gets wrong can be corrected in `voice-dictionary.txt` (`heard => written`, one per line).

### A skill from a pack does not show up

`coworker skills list` shows what Hermes sees. `kit add skills` installs the packs again without touching ones that are already there. If you already had a skill of the same name, the pack's copy was left out on purpose and the message says where yours is.

## Updating and removing

See [lifecycle.md](lifecycle.md).

## Reporting a problem

1. Run `kit report`. It prints the kit version, the hardware class, what is installed, what the checks found and the end of the install log, with your home folder, account name, machine name and anything shaped like a key replaced.
2. Read it. Only you know what else in it is private.
3. Open a bug report at https://github.com/AlveeeRahman/local-coworker/issues and paste it in, with the exact command you ran and what you expected.

For anything that could be misused (a way to run code, read a key, or write outside the install folder), do not open a public issue. Report it privately as [SECURITY.md](../SECURITY.md) describes.
