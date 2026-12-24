# Contributing

Local Coworker was built and tested on one Linux workstation. The most useful thing you can do is run it somewhere else and report what happened.

## Testers wanted

| Platform | State | What would help |
|---|---|---|
| Linux, NVIDIA GPU other than a 20 GiB card | Untested | A full install, then your measured launch profile (see below) |
| Linux, AMD or Intel GPU, or no GPU | Untested | Does the install finish with Hermes's own engine? Which models are suggested? |
| Linux on Wayland | Untested | Desktop control can only watch there today. What does the installer say? |
| macOS | Not supported yet | The installer refuses to run. Hermes, llama.cpp and DeskDive all support macOS, so the work is in `src/local_coworker/utils/hardware.py` (hardware scan), `src/local_coworker/install/steps/` (engine and build steps) and `install.sh` |
| Windows | Not supported yet | Same three files, plus a PowerShell entry point. WSL2 with an NVIDIA GPU may already work as Linux: please try it and say |

### A test report that helps

1. `./install.sh --dry-run` and paste the output. This changes nothing and shows what Local Coworker decided for your machine.
2. `bin/local-coworker hardware --json` (it prints hardware and tool versions, no personal data, but read it before posting).
3. If you ran a real install: the last 50 lines of `<install>/logs/install.log`, and the output of `local-coworker doctor`.
4. What you expected and what happened.

Open an issue with those. Remove anything you would rather not share; never post `.env`.

## Contributing a launch profile

On hardware Local Coworker has not seen, a large model starts with estimated settings. Once you have a window that works:

1. Run a retrieval test at that window (put a fact at the start of a prompt that fills it, ask for the fact at the end).
2. Copy `<install>/runtimes/llamacpp/launch-profiles.json` to `profiles/<gpu>_<ram>_<cuda>_<engine-tag>.json`.
3. Replace `"evidence": {"estimated": true}` with what you measured: tokens retrieved, prefill and decode speed, the date.
4. Open a pull request. `tests/test_install.py` checks the file's shape.

A profile is used only on a machine whose GPU name, VRAM, RAM (rounded to 8 GiB), CUDA version and engine build all match, so a wrong profile cannot leak onto other hardware.

## Code

- Python standard library only in `src/`. The installer must run before anything is installed.
- Every step must be safe to run twice, and must do nothing under `--dry-run` except print.
- Never run `sudo`, not even to test for it. Say what to install and let the person do it.
- Anything from the network is data: validate it where it enters, and pass text through `safe_text` before printing it.
- Anything downloaded is pinned in `config/versions.json` or `requirements/` (commit, hash-locked version, or checksum).
- Nothing in the repository may contain a real home path, a key, or a machine name. The tests check for absolute home paths and key-shaped strings in every file, and for the name of the user and machine running them.
- A number in the README or a profile needs a measurement behind it. Say what was not tested.

```bash
python3 -m unittest discover -s tests        # a few seconds
ruff check .                                 # the version in requirements/dev; CI runs the same
python3 tests/drive_tui.py                   # the full-screen interface, through a pseudo-terminal
./install.sh --yes --dry-run --root /tmp/coworker-test
```

### Releasing

A release is a tag. Set the version in `src/local_coworker/__init__.py`, give it a section in `CHANGELOG.md`, merge, then push the tag `v<version>`. The release workflow refuses a tag that does not match the version or has no changelog section, runs the tests, builds the files with `scripts/build-release.sh`, records build provenance and publishes. Nothing is uploaded by hand. `scripts/build-release.sh /tmp/dist` builds the same files locally, and the unit tests install from them through `get.sh` against a server on this machine.

Keep a pull request to one concern. For a new platform, a new engine or a change to the answers-file format, open an issue first.

## Upstream

Local Coworker applies patches to Hermes Agent, Tandem.cpp and DeskDive. Where a patch is generally useful it should go upstream, and Local Coworker should drop it once it lands. The DeskDive patches are tracked upstream: [issue 94](https://github.com/lymvista/DeskDive/issues/94) and [pull request 95](https://github.com/lymvista/DeskDive/pull/95) for the bar hand-off, and [issue 102](https://github.com/lymvista/DeskDive/issues/102) for the rest.
