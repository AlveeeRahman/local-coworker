# Installing a release, updating, and removing

## What the one-line install does

```bash
curl -fsSL https://github.com/AlveeeRahman/local-coworker/releases/latest/download/get.sh | bash
```

`get.sh` is a short script (read it: it is one function, about a hundred lines). It:

1. checks that this is Linux on x86_64 and that you are not root;
2. downloads `local-coworker-<version>.tar.gz` from the same release;
3. checks the archive against the SHA-256 written inside the copy of `get.sh` you fetched, and stops if they differ;
4. if the GitHub CLI (`gh`) is installed and signed in, asks it to verify the archive's build provenance;
5. refuses an archive that holds anything outside one folder named `local-coworker-<version>`;
6. unpacks it to `~/.local/share/local-coworker/versions/<version>`, checks that the new copy starts, and points `~/.local/share/local-coworker/current` at it;
7. starts `install.sh` from there.

It never runs `sudo`, and until the installer asks you where to install it writes only under `~/.local/share/local-coworker`.

Arguments go to the installer after `bash -s --`:

```bash
curl -fsSL .../get.sh | bash -s -- --dry-run      # print every command and file, change nothing
curl -fsSL .../get.sh | bash -s -- --yes          # ask nothing, take every default
```

| Variable | Effect |
|---|---|
| `LOCAL_COWORKER_VERSION=1.0.0` | Install that version instead of the one the script was released with |
| `LOCAL_COWORKER_HOME=/some/folder` | Keep the kit there instead of `~/.local/share/local-coworker` |
| `LOCAL_COWORKER_NO_RUN=1` | Download, check and unpack, but do not start the installer |
| `LOCAL_COWORKER_REQUIRE_PROVENANCE=1` | Stop unless `gh` verified the build provenance |
| `LOCAL_COWORKER_RELEASES=https://...` | Download from a mirror with the same layout as GitHub's releases |

To install a fixed version, use that release's own script: `https://github.com/AlveeeRahman/local-coworker/releases/download/v1.0.0/get.sh`.

## Checking a release yourself

Every release carries `SHA256SUMS` and a Sigstore provenance bundle. From a folder holding the downloaded files:

```bash
sha256sum -c SHA256SUMS
gh attestation verify local-coworker-1.0.0.tar.gz -R AlveeeRahman/local-coworker
```

The first proves the files are the ones the release lists. The second proves the archive was built by this repository's release workflow from the tagged commit, which a checksum published next to the file cannot.

What this does not cover: `get.sh` itself arrives over HTTPS from GitHub and is trusted because of where it came from. Its checksum is in `SHA256SUMS` and it is covered by the same provenance, so you can download it, verify it and then run it instead of piping it.

## Installing from source

For contributors, or to run an unreleased commit: get the repository with git and run `./install.sh` in it. A kit installed this way is updated with `git pull`, then `kit refresh`.

## Updating

```bash
kit update --check     # is there a newer release?
kit update             # replace the kit, then bring the install in line with it
```

`kit update` downloads the newest release, checks it against that release's `SHA256SUMS` (and its provenance when `gh` can), unpacks it beside the current one, makes sure it starts, switches to it, and runs `kit refresh`.

`kit refresh` applies the new kit's pins to your install: Hermes is moved to the pinned commit and patched, the kit's launchers, plugins and skills are copied again, and the add-ons, skill packs and trace-log settings you had are refreshed. Anything that takes a build or a large download is named and left to you: a changed engine pin (`kit add engine --rebuild`), a changed DeskDive pin (`kit add desktop --rebuild`), and model files, which are never replaced.

Nothing checks for updates in the background. You are on a version until you run `kit update`.

The previous version stays in `~/.local/share/local-coworker/versions/`. To go back, point `current` at it:

```bash
ln -sfn versions/1.0.0 ~/.local/share/local-coworker/current && kit refresh
```

Hermes has its own `hermes update`. It moves Hermes past the version this kit was tested with; `kit repin` moves it back.

## Removing

```bash
kit uninstall --dry-run    # what would be removed
kit uninstall              # remove the program, keep what you made
kit uninstall --purge      # delete the whole install folder
kit uninstall --kit        # also delete the kit itself (~/.local/share/local-coworker)
```

`kit uninstall` first stops the agent's background process and removes its login service if there is one. Then it removes:

- the program: Hermes, the engine, tools, caches, logs, the launchers, and the model files this kit downloaded;
- the commands in `~/.local/bin` that point at this install (`coworker`, `hermes-coworker`, `hermes-loop`, `hermes-brain`). A command that points somewhere else is left alone. The `kit` command stays, so you can install again; it goes with `--kit`.

It keeps, in the install folder: your notes (`ObsidianVault`), keys (`.env`), settings (`config.yaml`, `SOUL.md`), chat history, skills and plugins, the voice you recorded for spoken replies (`models/speech/voices`), and any model file you put there yourself. Install into the same folder again and they are picked up.

`--purge` deletes the folder with all of that in it. It asks first, and `--yes` is needed to do it without a terminal.

What it will not do:

- follow a link. Model files you linked with `--models-from` are links; the links go and your files stay where they are.
- remove a folder that is not recognisably an install, a link to one, your home folder or a system folder.

Left for you to remove if you want: the download caches of `uv` and `npm` (`~/.cache/uv`, `~/.npm`), and the line Hermes's installer may have added to your shell's startup file to put `~/.local/bin` on your `PATH`.
