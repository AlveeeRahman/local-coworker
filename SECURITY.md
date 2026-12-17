# Security

Local Coworker is an installer. It downloads and runs other people's software on your machine and writes your API keys to disk, so this page says what it checks, what it does not, and how to report a problem.

## Reporting a vulnerability

Please report privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability**, or go straight to <https://github.com/AlveeeRahman/local-coworker/security/advisories/new>. Don't open a public issue, pull request or discussion for anything that could be misused.

Say what you found, which commit you looked at (`git rev-parse HEAD`), and how to reproduce it. A small test that fails is the most useful thing you can send. You'll get an answer in the advisory thread, and the fix credits you there unless you'd rather not be named.

## What the installer does

- **It never runs `sudo`,** and it hides `sudo` from the Hermes installer and Hermes commands it runs. That matters because Hermes's own installer would otherwise install a missing system library (`libatomic1`) with `sudo -n` on a machine where sudo needs no password. When something needs root, this installer names the command and stops. It writes into one folder you choose, plus links in `~/.local/bin`, a note of the install folder in `~/.config/local-coworker/root`, and the `uv` and `npm` caches. Hermes's installer also adds `~/.local/bin` to your shell's `PATH` if it is missing.
- **Everything it runs is pinned.** Hermes Agent, Tandem.cpp, DeskDive, Ponytail, Superpowers, Humanizer, Caveman and the five skill packs are checked out at full commit hashes. A skill pack is copied file by file: links are never followed, a `.skill` archive whose entries leave its folder is refused, and a skill that names itself differently from its pin is refused. The Hermes installer script is checked against a SHA-256 before it is run. The browser tool is installed with `npm ci --ignore-scripts` from a lock file with integrity hashes. The two Python environments it creates (speech and speech recognition) are installed with `--require-hashes` from lock files. `pins.json` and `locks/` hold all of it.
- **Model files are checked.** Every file in the tested catalogue, the speech model and the recognition model is pinned to a repository commit, a byte size and a SHA-256, and is verified after download. A file that fails is deleted. A model you add by link is read from the commit its branch points at when you add it, and verified against the checksums Hugging Face lists for that commit.
- **A local file is not trusted because of its name.** With `--models-from`, a file is linked only if it matches the pinned checksum, or, where no checksum is known, has exactly the wanted name and size.
- **Your keys stay in one file.** API keys are written to `<install>/.env` with mode 600 and nowhere else: not to `config.yaml`, the log, the state file or a command line. Prompts for them are hidden. A key is checked for shape only; nothing is sent to a provider during install.
- **A token does not follow a redirect.** Downloads use https only. If a server redirects to another host, the `Authorization` header is dropped; a redirect to plain http is refused.
- **Data from the network is treated as data.** Repository listings, model headers and recommendation output are validated where they enter. File paths that try to leave their folder are dropped. Text is stripped of terminal control sequences before it is printed, so a model's name cannot redraw your screen or hide a prompt. A malformed model header is refused, within fixed limits on size and nesting.
- **Paths are quoted where a shell will see them.** The two speech commands Hermes runs through a shell are built from quoted paths, and an install folder containing shell or template characters is refused.
- **A dry run changes nothing.** `--dry-run` prints every command and file and exits. It creates no file, runs no downloaded code and fetches no package. It may read a repository listing from Hugging Face when you ask about a model.
- **Stages can be repeated.** An interrupted download resumes. A half-built add-on or environment is not mistaken for a finished one.

## What it does not do

- **It does not vet the software it installs.** Pinning proves you get the same bytes the project was tested with, not that those bytes are safe. Hermes Agent, Tandem.cpp and DeskDive are run as their authors wrote them, plus the patches in `patches/`, which you can read.
- **It does not sandbox the agent.** The installed agent runs commands, edits files and, with desktop control, moves your mouse and types, as your user. Hermes has its own approval prompts for dangerous commands; that is its protection, not this project's.
- **Desktop control is powerful by design.** While it is on, a model that reads the screen is acting on your desktop. Moving the mouse or pressing a key pauses it, Stop or double Escape ends it, and destructive actions wait for a click on Confirm that the model cannot make. It is off unless you choose it.
- **Models you add by link are not tested.** The installer checks that the file is the one Hugging Face lists and that it fits your machine. It does not know whether the model is any good or what it was trained to do. Two catalogue entries are labelled by their publisher as uncensored; they are never selected by default.
- **Checksums from Hugging Face protect against corruption and tampering in transit, not against a publisher who changes what they publish.** For the catalogue and the speech models the checksums are fixed in this repository, which does.
- **llmfit is version-pinned, not hash-pinned,** when it has to be fetched, and an `llmfit` already on your `PATH` is used as it is. It is only consulted for suggestions and only when you ask.
- **Voice typing sends your speech nowhere,** but what you say becomes a message to the agent like anything you type.

## Known limits

- The Hermes installer itself downloads Python, Node, ffmpeg and a browser. It verifies them against its own lock file; this project relies on that and pins only the installer.
- Building Tandem.cpp and DeskDive compiles C++ and Rust from the pinned commits with your compilers. Their build scripts run as you.
- **The speech engine's dependencies have known advisories.** The `qwen-tts` package requires exactly `transformers 4.57.3` and `accelerate 1.12.0`, and brings in `pillow` and `orjson` through a web demo this kit never starts; all four have published advisories, and none can be raised without breaking the package. Spoken replies are off by default. When on, that environment reads only the checksum-pinned speech model and the text of the agent's reply. Dependabot watches the lock file.
- **Skills are instructions the agent reads, and some bring scripts it may run.** The packs are pinned, so what you get is what was reviewed, but a pin is not an endorsement of every line. Leave out a pack you do not want at the skill-packs question, or remove them with `kit remove skills`.
- Tested on one machine. Behaviour on other hardware, on Wayland, on macOS or Windows is unknown; the installer refuses to start outside Linux x86_64.

## Supply chain

Every GitHub Action in this repository is pinned to a full commit and runs with read-only permissions unless a job needs more. Dependabot proposes updates to the Actions, the npm lock file and the Python lock files every week. CodeQL analyses the Python code and the workflows. The OpenSSF Scorecard workflow reviews the repository on every change to `main`. CI runs the unit tests on three Python versions, dry runs of the installer, and a real install on a clean machine.

The unit tests fail if any file in the repository contains something shaped like a key, an absolute home path, or the name of the machine or user running them.

## Supported versions

Only the latest commit on `main` gets fixes. There are no releases yet.
