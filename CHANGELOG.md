# Changelog

## 1.5.0 - unreleased

### Documentation

- The documentation site's address is now https://buildforpeople.dev/docs/local-coworker/. GitHub Pages keeps a mirror, and its canonical links point at that address. The `docs` workflow also packs the whole site as `local-coworker-docs.tar.gz`, with `docs-version.json` naming the commit, at the root of the Pages copy.
- The documentation site ships its own copy of Mermaid 11.17.2 for the diagrams, pinned by hash in `requirements/docs/vendor.json`, so no page loads code from a CDN.

### Fixed

- **A model could lose its tools without a word.** One wrong answer in the model test was enough to switch off the tools of a model that calls them well (Qwen4 35B-A3B), and nothing said so. It now takes five wrong answers in a row to the same question, and the test, `local-coworker doctor` and the chat each name the model, the reason and the command that turns the tools back on: `local-coworker profiles --model ID --tools on`. That choice stays, whatever a later test says.
- **Swarms ran out of context.** A model started without its launch profile, or from a profile that did not say how many conversations it serves, ran with four places over one shared window. Each agent was told its context was full, compacting did not help, and Hermes then emptied the chat. Every conversation now has the full window to itself, and a chat that cannot be shortened is kept (`compression.on_exhausted: keep`). `local-coworker doctor` reports an install in the old state, and Hermes logs a profile that belongs to another engine.
- **A worker stopped answering in long work.** With two full windows and Hermes's batch size, the 9B filled a 20 GiB card to the last 0.2 GiB. When the engine needed one more buffer, each request failed with "Compute error" and the worker hung in retries. Models with several conversations now use smaller batches, which freed 1.1 GiB and read as fast. The engine also kept extra working buffers that grow with a conversation: 1.7 GiB went at once when a conversation of 200,000 tokens began to write. They are off now, at a cost of about 1% speed, and both windows of the 9B hold 247,000 tokens at the same time with 2.1 GiB to spare. `doctor --models` watches the free memory while conversations run and says when it is tight; with `--full` it fills every window at once, not only one.
- `@` lists the files and folders of the working folder, and puts a name with spaces in quotes so the file is really attached. A bare `/` lists a short menu of commands instead of everything, and no folders.
- `/compact` could make a short chat longer, because its summary was bigger than the messages it replaced. The chat now stays as it is and the answer says why. Hermes checked this only when it compacted by itself.
- **The first message could fail with "Gateway starting: deadline".** Hermes loads its plugins on one thread and itself on another, and each could end up waiting for the other. The chat then waited a minute for a background process that never came. It happened in 1 of 40 starts here, and Hermes 1.0.8 has it too. Hermes now waits for the plugins first.
- The browser and desktop tools start when Hermes's background process was started without a screen, for example at login. The browser opens a window you can watch when there is a screen, because search sites turn hidden browsers away. Hermes's own browser tool no longer competes with it.
- Workers start without the `advanced-delegation` add-on as well. Before, Local Coworker set up their routes even when nothing provided them, and every helper agent failed at once.
- DeskDive no longer waits 60 seconds after opening a page on a plain window manager. An installed DeskDive is built again when its patches changed.
- `local-coworker refresh` keeps skills that you or the agent changed, and puts Local Coworker's version beside them. It also keeps worker routes you named yourself, and brings the browser and desktop parts up to date.
- The chat, the browser and desktop launchers, and `local-coworker doctor` use only their own install when a computer has two. Before, a `HERMES_HOME` set for another Hermes sent the chat there. Now that variable counts only when it names a folder Local Coworker installed.
- `local-coworker add engine` rewrites the launch profiles for the new engine, and `add desktop` can replace DeskDive while it is running. Before, the first left the models on Hermes's own settings until `profiles` was run, and the second stopped with "Text file busy".
- The agent's prompt (`SOUL.md`) sends it to Playwright for web pages. It still named Hermes's own browser tool, which is off when Playwright is installed. The section Local Coworker added is replaced where you left it unedited; in an edited one only that sentence changes.
- Workers are asked for their finding, not for the contents of files, which filled the main model's context.
- Loosely worded requests to a swarm. A worker saw only the task the main model wrote, so one misread word sent it looking for the wrong thing. It now gets your own words too, but never through a cloud service that does not have them already. A worker whose searches keep finding nothing is told to read the material instead of trying the next pattern, and "not found" has to name the closest thing that was found.
- A worker's right answer was turned down when the main model left the optional answer format empty (`{}`), which local models often do. The worker had to answer again as JSON, and a password found in a file then arrived as `***`.
- A worker that was given one file, searched the whole folder and took a match from the file next to it is told so, with the path of its own file. A task that asks for a long file to be sent back in full is refused at once: such an answer is cut, and the workers wrote for minutes.
- A small model could get stuck: writing one endless search pattern for seven minutes, or asking 196 times for a part of a file it already had. The first is now cut and asked for again; the second is told which line to read next, and ends after ten refusals in a row. A worker takes 60 steps at most.
- A worker that asked for all parts of a long file at once got the first lines of most of them, because the rest was over the limit for one turn, and answered from that. When it asked for a part again, it was told that it already had it. The parts now come in the order of the file, as many as fit, and one that was taken out can be read again.
- A search that finds nothing says that this proves nothing, and names the PDF and Office files it could not look into. A saved web page is marked as data when the agent opens it again.
- **Swarms on Hermes's own engine.** Without Tandem, a model still opened four places over one shared window, the fault above. Local Coworker now sets windows, conversations and tools for that engine too, and a model without a measured window serves one conversation at a time.
- A cloud model chosen in the installer got the provider of the local models, and every message failed with "The local model server is turned off". It now gets the provider your key belongs to, and an update repairs an install that has the fault.
- `refresh`, and adding a model or worker, took back choices: a cloud model as the main model, a plugin or tool server turned off, how hard a model thinks, tools turned on or off by hand. They stay.
- Skill packs and add-ons stayed at the version they were first installed at. An update now brings them to the version the release pins, unless you changed them.
- `local-coworker remove plugins` can take out a plugin that is no longer offered, and `remove model` the reasoning setting of a model with a dot in its name.
- `local-coworker add engine --rebuild` and `add desktop` stopped at the first new version or changed patch, because git refuses to move a source folder that carries changes. They now set those aside (`git stash`) and go on.
- A model picked from llmfit's list no longer breaks the question about the main model and the worker.
- **Ponytail was on in every chat.** Its rules came in by themselves and won over your own words: asked for one line, the model wrote two. It now comes in only where you ask for it, with `/ponytail` or by name, and only in that chat. See [Workflow add-ons](docs/guides/add-ons.md#what-was-changed).
- A model that read the first and the last part of a file took it for the whole file and said that something in the middle was not there. The reading tool now names the lines that were skipped.
- The installer stopped with "ldconfig: not found" where `/usr/sbin` is not in the search path, as for ordinary users on Debian.
- In the classic chat, Escape did not close a question that waits for an answer. It does now, as in the chat window, and the question counts as not answered.
- A model that found a file locked tried `sudo`, then changed the file's permissions to read it. It now says that the file is locked and goes on with the rest.
- An install folder inside a git repository of yours: a patch that git skipped there was reported as already applied.

### Added

- **DeskDive is part of every install** on a machine with a screen and a model that reads images. The installer builds it with its four patches and fetches Rust for the build when the machine has none. `local-coworker doctor` checks that it is installed, finds the display and can work the screen, and says what to do when it cannot. `local-coworker update` builds it again when its version or a patch changed. `local-coworker remove desktop` takes it out for good.
- **Hermes no longer updates itself.** `hermes update`, the web dashboard, messaging apps, the background check and the daily plugin update are all stopped, and the agent is kept from doing it too. New Hermes versions come with Local Coworker releases, tested with its patches. See [How Hermes is updated](docs/about/hermes-updates.md).
- **Updates can be undone.** `local-coworker update` and `refresh` make a backup first, check afterwards that Hermes starts and that every setting, skill, plugin, chat and model is still there, and go back by themselves when something fails, when you press Ctrl-C or when the terminal window is closed. `local-coworker rollback` goes back on request.
- `scripts/check-hermes.py`, for maintainers: newer Hermes releases with their security fixes first, and a trial of one of them with the patches and their tests.
- The installer asks for the **main model and a small worker**, and offers a small one when none was picked. `local-coworker worker` shows or changes it.
- **`local-coworker doctor --models`**, `/doctor models` in the chat, and a question at the end of the install: starts each model at its window and checks that it fits, calls tools, reads images and keeps parallel conversations apart. `--fix` sets what does not fit to what does; `--full` fills the whole window once.
- **A swarm uses the graphics card it finds.** The installer measures the worker model with three short loads and writes a table: how much context 1, 2, 3 ... workers each get on this machine, with fallbacks for when memory is short. A 9B on a 20 GB card runs four workers with 131,072 tokens each, seven with 99,328, or thirteen with 68,608; before, only two ran at once. A swarm looks its row up when it starts and steps down by itself. `local-coworker swarm` shows the table and changes a row. See [A swarm](docs/guides/models.md#a-swarm-how-much-context-each-worker-gets).
- **Each worker of a coding swarm has its own copy of the project.** Workers no longer write over each other in a git project. Their changes come back into your folder, uncommitted, all of them or none; where two changed the same lines, the second one's work stays on a branch and you are told. A file of yours that git does not show is never overwritten, and text of yours that was not committed yet can be brought back.
- **A worker cannot say it is done before it has read what it was given.** Small models stop at the first thing that looks like the answer, or answer without opening the file. The program now counts every line a worker gets to see of the files its task names, sends it back to the exact line up to five times, and marks the result incomplete, with the unread lines, when that does not help. `delegation.check_reading: false` turns it off.
- **A worker shortens its own notes.** When its share of the context is about 85% full it writes down what it found and where to go on, with everything still in sight. Its task stays in full, findings that newer notes leave out are carried along, and the program adds how far each file was read. Before, a summary made from the first and last lines of each result lost what stood in the middle.
- **When a worker, a check or a copy step fails, there is one second try in another way, and no third.** If that fails too, the main model does the part itself, and a line under the answer names what the workers did not do. When your words leave open how much of a file is meant, the work goes on and one line says what was assumed. See [When something fails](docs/guides/models.md#a-swarm-how-much-context-each-worker-gets).
- The main model gets a short result from each worker: up to 8,000 characters, less when there are many. A longer one is kept in full in a file.
- **`/brain`, `/vault` and `/obsidian`**: continue the last chat, save, search or open your notes. Every chat is saved to the vault by itself after one long request or two short ones and before each compaction, and is given back to the model afterwards.
- **`/read FILE`** reads PDFs and pictures with GLM-OCR on the graphics card (`local-coworker add reader`).
- **`/playwright`** and **`/deskdive`** choose between the agent's own browser and your screen. The one skill that covered both is replaced by one for each.
- Tools follow the model: one that cannot call tools is offered none, and the commands that need them are hidden. `doctor --models` decides that only after five wrong answers in a row to the same question, because good models miss one now and then.
- **Raven** (`local-coworker add raven`, then `local-coworker raven`): a second chat in front of Hermes, on the same local model. `local-coworker default-chat raven` makes it the one that opens. Its online skill catalogue is off, and dangerous commands that Hermes asks about are refused instead of approved unseen.
- The chat opens under its own name, Local Coworker, with Hermes Agent and its version named below it. `/skin default` brings back Hermes's banner.
- Models: Muse Glimmer 1.5 30B, Loyal 6GB (ternary, about 6 GB for a 27B model).
- **Sixteen more skills.** Deep research with several workers, fact checking (`hall-hunter`), local PDFs with OCR, long jobs, Hugging Face, machine learning, Blender (four), Three.js, writing skills and MCP servers (`skill-creator`, `mcp-builder`, `mcp-server-builder`, `skill-tester`), and planning a workflow for several agents (`agent-workflow-designer`). Six of them are in this repository, in `agent/skill-packs/`; the rest are fetched at pinned commits.
- How to use the skills you already have in Claude Code: one setting, nothing copied. See [Skills](docs/guides/skills.md#skills-you-use-in-claude-code).

### Changed

- **20 chat commands are turned off**, neither listed nor run: those for messaging apps, cloud accounts and Hermes's own upkeep. One setting, `slash_commands.disabled`, holds the list. Questions before risky commands work as before. See [Commands that are turned off](docs/reference/chat-commands.md#commands-that-are-turned-off).
- Every skill can be typed as a command. A skill with the name of a built-in command gets `-skill` behind it, such as `/obsidian-skill`; before, it could not be reached.
- **One command, `local-coworker`.** Without a word it opens the chat; `add`, `doctor`, `update` and the rest are its own; every other word goes to Hermes, as `coworker` did. The command `kit` is gone, and `coworker` is kept where it exists. Renamed: `probe` is `hardware`, `deps` is `dependencies`, `repin` is `restore-hermes`, the component `overlay` is `agent-files`, `uninstall --kit` is `uninstall --program`. The old words still work. An install made before is carried over by the next command that touches it, and earlier versions can update to this one.
- **A shorter prompt.** Hermes's own prompt repeats itself in four blocks (keep going, check your work, do not invent), tells the model to load skills "even if you think you could handle the task", and hands every worker the full skill list. Each rule is now said once, the main model loads a skill when one fits, and a worker gets only what it can use. `agent.prompt_style: full` brings the long one back. See [What the model is told](docs/concepts/prompt.md).
- **A plainer folder layout.** Settings are in `config/`, the program in `src/local_coworker/`, what goes into the agent in `agent/`, locked packages in `requirements/`, an example in `examples/`. See the layout in the README.
- **A chat starts lighter.** No skill is loaded in full at the start; each is loaded when a request needs it. Hermes's tool for hosted connections is no longer offered. With the shorter prompt, what the model reads before your first word is about a third less: 18,789 tokens became 11,757 on a fresh install. To load a skill with every chat, add its name to `bin/.launch-skills`; to have the connections tool back, take `connections` out of `agent.disabled_toolsets`.
- **One request ends after 90 steps**, and the model is told at three quarters of them to finish what it has. Before, nothing stopped a model that went in circles. "Go on" continues; `agent.max_turns` is the number.
- **A new skill comes in one way: written with `skill-creator`, shown to you in full, saved when you type `Y`.** The question comes from the program, not from the model, and right after the draft; `N`, Escape or no answer within an hour saves nothing and keeps the draft (`/skills pending`, `/skills save ID`). What is saved is, character for character, what was shown. A change to a skill is shown and asked about in the same way, also one you type into the web dashboard. A draft is tried on a throwaway copy first, so you are not asked about one that could not be saved. A skill that a command, a program or a download put into the skills folder is not used, and one that was changed there drops out of use until you save it. A skill you deleted stays deleted, whatever copies it back, until you save it again. Scripts and scheduled jobs that the agent starts are under the same rule, and imported profiles and backups do not bring their own list of saved skills. Skills from the installer and its updates work as before, as long as they are the pinned ones, and an update takes over every skill and bundle an install already has. `skill-creator` is now in every install. What the rule cannot stop is in [Security](docs/concepts/security.md#skills-and-plugins).
- **You say how many workers a swarm has.** "Use seven workers" starts seven; before, more than five were refused. Workers run on the small worker model, and on a larger one only when you ask for it by name.
- **One way to control the screen.** `/computer-use`, the words "computer use" and a plain "do this on my screen" all go to DeskDive. Hermes's own tool for the screen is off while DeskDive is installed, and comes back with `local-coworker remove desktop`.
- An update brings these to an install made before. It fills in only what you had not set, takes out of the start list only what Local Coworker had put there, and does each once, so what you change afterwards stays.
- Context windows go up to 272K, or what the model was trained for, also for dense models. A smaller window is faster; choose one with `local-coworker profiles --context`.
- Tandem.cpp v0.7.3.
- **Skill packs and plugins that are no longer offered:** `pm-ba` (five skills), `avoid-ai-writing`, `security-threat-model` (the model finds the same threats without it, and the plugin `hermes-security` has its own) and the plugins `planning-with-files`, `hermes-lcm` and `agent-importers` with its command `import-agent`. An install that has them keeps them. `local-coworker remove skills` and `remove plugins` still take them out, and `local-coworker plugins remove agent-importers` the last one.
- Removed from the catalogue: Muse Glimmer 30B (replaced by 1.5) and Inkling 2 Mini. An answers file that names them stops with a message; an installed copy keeps working.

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

- Skill packs: Hermes's own optional skills `llm-wiki`, `research-paper-writing`, `grill-me` and `ast-grep` (from the pinned Hermes commit plus this project's patches), and `avoid-ai-writing`.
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
