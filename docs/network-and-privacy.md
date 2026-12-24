# What contacts the network, and what is collected

## Local Coworker collects nothing

The installer and the `local-coworker` command send no usage data, crash reports or identifiers anywhere, and have no code to do so. There is no account and no sign-in. Nothing checks for updates unless you run `local-coworker update`.

## What the installer downloads, and from where

Everything is fetched over HTTPS and pinned by commit, lock file or SHA-256 (see [SECURITY.md](../SECURITY.md)).

| When | Host | What |
|---|---|---|
| `get.sh`, `local-coworker update` | `github.com` | Local Coworker's release archive and its checksum list |
| Installing Hermes | `raw.githubusercontent.com`, `github.com` | Hermes's installer script (checked against a pinned SHA-256) and Hermes itself at a pinned commit |
| Installing Hermes | hosts chosen by Hermes's installer | Python, Node, ffmpeg and a browser, which Hermes's installer downloads and checks against its own lock file |
| Building DeskDive | `static.rust-lang.org`, `index.crates.io`, `static.crates.io` | Rust itself, only when the machine has none that is new enough (pinned SHA-256), and the packages in DeskDive's lock file |
| Engine, desktop control, add-ons, skill packs | `github.com` | Tandem.cpp, DeskDive, Ponytail, Superpowers, Humanizer, Caveman and the skill packs, each at a pinned commit |
| Models, speech, voice typing | `huggingface.co` and its download hosts | The model files you chose, each checked against a pinned SHA-256 |
| Browser tool | `registry.npmjs.org` | Playwright MCP, from a lock file with integrity hashes |
| Raven | `github.com`, `pypi.org`, `files.pythonhosted.org` | Raven's release file and its Python packages, installed with `--require-hashes` |
| Speech and voice typing | `pypi.org`, `files.pythonhosted.org` | Python packages, installed with `--require-hashes` |
| Only when you ask: `local-coworker models suggest`, `local-coworker models llmfit`, `local-coworker models inspect`, a pasted link | `huggingface.co`, `pypi.org` | Model listings, and llmfit if it is not already installed |

A Hugging Face token (`HF_TOKEN`) is sent only to `huggingface.co`; it is dropped if a download is redirected to another host.

## What runs on your machine and what does not

Local models, speech and voice typing run on your machine. What you type or say goes to the model you chose: if that is a local model, it stays on the machine.

It leaves the machine when:

- you chose a cloud model. Your messages, and the files and tool results the agent puts in front of the model, go to that provider under its terms.
- the agent uses a web tool. Searching and reading pages sends the query or the address to the search service and the sites involved.
- you install a plugin or skill that calls a service.

## Hermes's own behaviour

Hermes Agent is a separate project with its own network behaviour, and Local Coworker does not change its code beyond the small patch described in the README.

- **Telemetry.** Hermes can collect aggregate usage counters and, separately, upload them. Both are off unless you turn them on, and on a first run Hermes asks whether you want to help. This installer answers that question with "no" in `config.yaml` (`telemetry.shared_metrics.enabled: false`, `send: false`) unless you have already answered. Change it with `local-coworker setup telemetry`.
- **Catalogues and update checks.** On the test host Hermes kept a cached model catalogue (`models_dev_cache.json`) and a folder of plugin update checks, so expect it to fetch those from time to time. This was observed, not traced call by call; Hermes's documentation is the authority on what it contacts.
- **The trace log** (`local-coworker add traces`) is written to a local file and is never uploaded by Local Coworker.

## Raven's own behaviour

Raven is a separate project too, and optional. By default it sends the text of your messages to an online skill catalogue (`skillhub.evermind.ai`) and looks for updates. Local Coworker switches both off. Raven has web tools of its own, which contact the sites and search services involved, and it keeps its usage counts and traces in `raven/` in the install folder.

## Keys

Cloud keys are written to `.env` in the install folder with mode 600, and nowhere else: not to the log, the state file or the command line. `local-coworker report` replaces anything shaped like a key before printing.
