# Changelog

## Unreleased

- The documentation site's address is now https://buildforpeople.dev/docs/local-coworker/. GitHub Pages keeps a mirror, and its canonical links point at that address. The `docs` workflow also packs the whole site as `local-coworker-docs.tar.gz`, with `docs-version.json` naming the commit, at the root of the Pages copy.
- The documentation site ships its own copy of Mermaid 11.17.2 for the diagrams, pinned by hash in `locks/docs/vendor.json`, so no page loads code from a CDN.

## 1.0.3 - 2026-12-18

- Documentation for every feature and skill: a page on how DeskDive was fixed and integrated, every one of the 64 skills an install can hold, the workflow add-ons, the trace log, checking and measuring, every `kit add` component, and every setting the kit writes. A test fails when something the kit can install or run is missing from the docs.
- Documentation site: getting started, guides, concepts, reference and help, in `docs/`, built with MkDocs and the Material theme in the Ember colours. The command, model-catalogue and pack references are generated from the code (`scripts/docs-reference.py`) and a test fails when they fall behind. The `docs` workflow builds the site with `--strict` on every change and can publish it to GitHub Pages.
- An answers file's `model_links` is now read. The example file and the installer's own advice named it, but it was ignored.
- An answers file may give a choice as a number, such as `"context_window": 131072`.
- `kit uninstall` removes the built engine (`engine/`), which it had left behind, and keeps the voice you recorded for spoken replies (`models/speech/voices/`), which it had deleted.
- Ember is drawn on a finer grid, 18 by 23 instead of 14 by 18, so its pixels are about 30% smaller and the flame and head are rounder. The face, colours and dark version are unchanged. The app icon now fills most of its tile. The README banners and the social preview now use the ad's end card: Ember, the wordmark, "When your AI subscription fails you, local-coworker saves you." and the page link, in a dark and a light version. `build_logo.py` follows the grid's size, and the first drawing stays in `ember.json` as `grid_v1`.
- Release archives and GitHub's source downloads no longer include `docs/assets/` (the logo, banners and their source). The README says the local-coworker name and the Ember logo are not covered by the MIT licence.
- A banner at the top of the README with Ember, the local-coworker mascot, in a light version and a dark version for dark mode. The banners, logo SVGs, a 512 px app icon and the 1280 by 640 social preview are in `docs/assets/`, and `docs/assets/logo/source/build_logo.py` rebuilds them all from the saved sprite grid. The README's opening line now says what this is: an easy, plug-and-play local Hermes Agent. The README banners are cut to the drawing (1280 by 384); the social preview stays 1280 by 640, and the build script makes both.
- `.github` is no longer marked export-ignore, which had hidden the workflows from OpenSSF Scorecard's scanner; the release build leaves it out by name instead.
- Badges at the top of the README, in the Ember palette: release, licence, OpenSSF Scorecard, CI, CUDA build and CodeQL, all read live. A unit test keeps typed-in badges out. Under the banner, the heading and tagline it already shows are not repeated.

## 1.0.2 - 2026-12-17

- The context window is chosen from each model's own header and the machine's VRAM: the largest of 272K, 200K, 128K, 65K and 32K whose cache fits beside the model. Before, it was a guess from VRAM alone for mixture-of-experts models and a fixed 65K for dense ones.
- The installer asks about it (automatic by default), and `kit profiles --context TOKENS|auto [--model ID]` changes it afterwards. A chosen window is remembered across `kit profiles`, `kit refresh` and added models.
- The profiles stage prints each model's window and whether it was measured or estimated.

## 1.0.1 - 2026-12-17

Documentation only.

- Acknowledgements in the README: whose work each part is, and what this project changed in it.
- `docs/desktop-and-browser.md`: how Playwright and DeskDive divide the work, what the three DeskDive patches change and why, and the measurements behind the speed choices.

## 1.0.0 - 2026-12-17

First release.

- Skill packs `documents` (docx, pptx, xlsx; PDF stays with Hermes's own skill) and `security-review`; Hermes's `agent-importers` with the add-ons; opt-in plugins `bubblewrap` (refused where a trial sandbox does not start) and `hermes-security`.
- Downloads are tried again when a server is busy or rate-limiting (429, 5xx) or the connection drops.

- Reproducibility, after arXiv:2512.22387: `dependencies.json` declares everything the kit needs from the machine; a test fails if the code calls an undeclared program; the installer checks the whole list before changing anything (`kit deps`); CI installs in bare Ubuntu, Debian and Fedora containers with only the declared packages; the engine is built in NVIDIA's CUDA 12.4, 12.8, 13.0 and 13.5 containers. Each install records the versions it was made with.
- `--cuda-arch` builds the engine for a GPU generation that is not in the machine.
- Static checks in CI: pyflakes and shellcheck.

- Skill packs: Hermes's own optional skills `llm-wiki`, `research-paper-writing`, `grill-me` and `ast-grep` (copied from the pinned checkout), and `avoid-ai-writing`.
- Extra plugins, off unless chosen: `planning-with-files` and `hermes-lcm`. `kit add plugins`, `kit remove plugins`.
- One role for each skill: a "Which skill for which job" section in `SOUL.md`, generated from what is installed, and a `kit doctor` check that no two skills share a name.
- One-line install: `get.sh` downloads a release, checks it against a SHA-256 carried in the script, verifies build provenance when the GitHub CLI is present, and starts the installer. Releases are built by a workflow with Sigstore provenance.
- `kit update` and `kit refresh`: replace the kit with the newest release and bring the install in line with its pins.
- `kit uninstall`: removes the program and keeps your notes, keys and settings; `--purge` removes the folder. It never follows a link.
- `kit report`: a description of the install with names, the home folder and key-shaped text replaced, for bug reports.
- The launchers start Python in isolated mode, so a folder called `kit` where you stand, or a `PYTHONPATH`, cannot replace the kit's code.
- A new install answers Hermes's telemetry question with "no" unless you have already answered it.
- Documentation: troubleshooting by symptom, installing and removing, and what contacts the network.

- Skill packs: nine skills from five repositories, each fetched at a pinned commit, with a question in the installer and `kit add skills` / `kit remove skills`. The `agent-reach` research skill ships with the kit.
- `sudo` is hidden from the Hermes installer the kit runs, and a missing `libatomic` stops the install with the command to run.
- The Qwen4 catalogue entry pins the upstream revision the measurements were made with.

- One-script install of Hermes Agent with local models, project memory, browser control, desktop control, spoken replies and voice typing.
- Full-screen terminal installer (Python `curses`), with whiptail, plain-prompt and answers-file alternatives, and a review step that lets you change answers.
- Engine choice: Tandem.cpp, or Hermes's own llama.cpp.
- Models from a tested catalogue, llmfit, Hugging Face's trending list or a pasted link. Every catalogue file is pinned by commit, size and SHA-256.
- Voice typing with NVIDIA's Nemotron streaming model as the default, Whisper as the alternative, and a text processor with a personal word list.
- `kit doctor`, `add`, `remove`, `list`, `default`, `models`, `profiles`, `repin`, `adopt`.
- Hardening after an independent review: tokens do not follow redirects to other hosts, network data is validated and stripped of terminal control sequences where it enters, downloads are bounded and verified, speech commands are built from quoted paths, install stages survive interruption, and `--dry-run` runs no downloaded code.
