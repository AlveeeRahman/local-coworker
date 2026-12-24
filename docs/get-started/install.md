# Install

<span class="applies-to">Applies to release 1.5.0 · Linux x86_64 · run as your own user, not root</span>

## Before you start

- Check the [system requirements](requirements.md). At the least you need `python3`, `git`, `curl` and `libatomic1`.
- Decide where it goes. Everything is put in one folder, `~/coworker` unless you choose another.
- Have your API keys ready if you want cloud models. They are optional.

## Install with one command

```bash
curl -fsSL https://github.com/AlveeeRahman/local-coworker/releases/latest/download/get.sh | bash
```

This downloads the latest release, checks it, and starts the installer. In order, `get.sh`:

1. checks that this is Linux on x86_64 and that you are not root;
2. downloads `local-coworker-<version>.tar.gz` from the same release;
3. checks the archive against the SHA-256 written inside the copy of `get.sh` you fetched, and stops if they differ;
4. asks the GitHub CLI to verify the archive's build provenance, if `gh` is installed and signed in;
5. refuses an archive holding anything outside its one folder;
6. unpacks it to `~/.local/share/local-coworker/versions/<version>`, checks that it starts, and points `~/.local/share/local-coworker/current` at it;
7. starts the installer from there.

It never runs `sudo`. Until the installer asks you where to install, it writes only under `~/.local/share/local-coworker`.

!!! tip "Read it first"
    `get.sh` is one short function. To read and verify it before running it, download it from the [latest release](https://github.com/AlveeeRahman/local-coworker/releases/latest), check it against the release's `SHA256SUMS`, then run `bash get.sh`. [Checking a release yourself](../lifecycle.md#checking-a-release-yourself) shows how to verify its provenance too.

### Passing options

Options for the installer go after `bash -s --`:

```bash
curl -fsSL .../get.sh | bash -s -- --dry-run      # print every command and file, change nothing
curl -fsSL .../get.sh | bash -s -- --yes          # ask nothing, take every default
curl -fsSL .../get.sh | bash -s -- --root ~/ai    # install somewhere else
```

`get.sh` itself is controlled by environment variables, such as `LOCAL_COWORKER_VERSION=1.0.0` to install an older release: see [Environment variables](../reference/environment-variables.md#the-one-line-installer).

## Install from source

For contributors, or to run an unreleased commit. Get the repository with git, then:

```bash
cd local-coworker
./install.sh
```

A copy installed this way is updated with `git pull` and then `local-coworker refresh`, not with `local-coworker update`.

## What happens next

1. **The machine is scanned.** The first screen shows what the installer found: the GPU, its memory and driver, the CUDA version the driver supports, memory and cores, free disk space, the display and the system. Nothing has changed yet.
2. **You answer a few questions.** Install folder, which models, which tools. Every question has a default; pressing Enter throughout gives a working install on hardware that can run one of the tested models. [The installer, question by question](installer-walkthrough.md) describes each one.
3. **Missing software is named.** Before anything is changed, the installer checks every program the chosen parts need and lists what is missing, with the package to install.
4. **You review the plan.** The last screen lists what will be installed: each model with its size, the engine, the context window, keys, skill packs, plugins and tools. Choose *Install*, *Change something* to go through the questions again from your answers, or *Cancel*.
5. **It installs.** Each step prints what it does. Building the Tandem engine takes about ten minutes; downloading models takes as long as your connection needs.
6. **It checks itself.** At the end `local-coworker doctor` runs and reports what works.

The questions appear on a full-screen terminal screen. If that looks wrong in your terminal, use `--ui plain` for numbered prompts or `--ui dialog` for dialog boxes (needs `whiptail`).

!!! note "If it stops half way"
    Run the same command again. Every step checks what is already there and continues from it, and large downloads resume. The message names the step that stopped, and `logs/install.log` in the install folder has every command that ran.

## Useful options

| Option | Use it to |
|---|---|
| `--dry-run` | See every command and file the install would use, and change nothing |
| `--yes` | Take every default without asking |
| `--answers FILE` | Read the answers from a JSON or TOML file. See [Installing without questions](../guides/unattended.md) |
| `--root DIR` | Install somewhere other than `~/coworker` |
| `--models-from DIR` | Link model files you already have instead of downloading them again |
| `--no-tandem` | Use Hermes's own engine and build nothing |
| `--ui plain` | Numbered prompts instead of the full-screen interface |
| `--assume-vram GIB` with `--dry-run` | Plan for a GPU you do not have, to see what would be chosen |

All options: [`local-coworker install`](../reference/commands.md#install).

## What is written to your machine

- The install folder (`~/coworker` by default), holding the agent, the engine, the models, your notes, your keys and the settings.
- Three commands in `~/.local/bin`: `local-coworker`, `hermes-loop` and `hermes-brain`. A command that already belongs to another install is left alone.
- With the one-line install, Local Coworker itself in `~/.local/share/local-coworker`.
- A note of where the install is, in `~/.config/local-coworker/root`.
- The download caches of `uv` and `npm`.
- If `~/.local/bin` is not on your `PATH`, one line in your shell's startup file, added by Hermes's installer.

[Files and folders](../reference/files-and-folders.md) describes what is inside the install folder.

Next: [The installer, question by question](installer-walkthrough.md), or go straight to [First steps](first-steps.md) if it has finished.
