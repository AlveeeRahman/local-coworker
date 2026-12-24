# Security model

local-coworker downloads and runs other people's software, writes your API keys to disk, and installs an agent that runs commands on your behalf. This page sets out what it protects, what it does not, and what is left to you. The full policy, including how to report a vulnerability, is the [Security policy](../about/security-policy.md).

## The short version

| | Protected | Not protected |
|---|---|---|
| **What you install** | Every download is pinned by commit, lock file or SHA-256, so you get the exact bytes that were tested | Pinning does not prove those bytes are safe. Nothing here vets the upstream software |
| **Your keys** | One file, `.env`, mode 600. Never in the log, the config, the state file or a command line | Anything the agent can read, including keys, can end up in what it sends to a model |
| **Your machine** | The installer never runs `sudo` and writes to one folder | **The agent runs with your user's full access.** Nothing here is a security boundary around it |
| **Releases** | Each release's checksum is inside `get.sh`; build provenance is recorded with Sigstore | `get.sh` itself is trusted because it came from this repository over HTTPS |

## The installer

- **No root.** It never runs `sudo`, and it hides `sudo` from the Hermes installer it runs. When something needs root, it names the command and stops.
- **Pinned downloads.** Hermes Agent, Tandem.cpp, DeskDive, the add-ons, the skill packs and the plugins are fetched at full commit hashes. The Hermes installer script is checked against a SHA-256 before it runs. The browser tool comes from an npm lock file with integrity hashes and is installed with scripts disabled. The speech and voice-typing environments are installed with `--require-hashes`.
- **Checked model files.** Every catalogue file, and the speech and recognition models, are pinned to a commit, a byte size and a SHA-256, and checked after download. A file that fails is deleted. A model added by link is verified against the checksums Hugging Face lists for the commit its branch pointed at when you added it.
- **Network data treated as data.** Repository listings, model headers and recommendations are validated where they enter. Paths that try to leave their folder are dropped. Text is stripped of terminal control sequences before printing. A token is dropped when a download is redirected to another host, and a redirect to plain http is refused.
- **A dry run changes nothing.** `--dry-run` creates no file, runs no downloaded code and fetches no package.

## The agent

!!! danger "The agent is not sandboxed"
    The installed agent runs commands, edits files and, with desktop control, moves your mouse and types, all with your user's access to your files, processes and network. Hermes asks before commands it judges dangerous (`approvals.mode: smart`, in which a model decides which commands need your say). That reduces accidents. It does not contain a model that has been misled by a web page or a file it read.

If you need containment:

- run the agent in a virtual machine, or use one of Hermes's container back ends;
- or turn on the [bubblewrap plugin](../guides/plugins.md#bubblewrap-the-sandbox), which runs commands with the system read-only and your keys hidden, but has no system-call filter and all-or-nothing network;
- and do not give it keys or folders you would not hand to a stranger's script.

### Prompt injection

A web page, a document or a repository can contain text written to steer the model. The agent reads such text as part of its work. Treat output that came from untrusted content with care, especially before letting the agent run commands, send messages or use desktop control afterwards.

### Desktop control

While it is on, a model that reads your screen acts on your desktop. Moving the mouse or pressing a key pauses it, **Stop** or **Escape** twice ends it, and destructive actions wait for a click on **Confirm** that the model cannot make. It is part of an install on a machine with a screen: leave it out at the installer's *Tools* question, or take it out with `local-coworker remove desktop`.

## Skills and plugins

Skills are instructions the agent reads, and some bring scripts it may run. Plugins are code that runs inside the agent on every turn. Every pack and plugin is pinned, so what you get is what was reviewed, but a pin is not an endorsement of every line. Leave out what you do not want at the install, or remove it with `local-coworker remove skills` and `local-coworker remove plugins`.

**A skill is used only when it was installed by Local Coworker or saved by you.** A new one is written with `skill-creator` and shown to you with the text of every file. The program, not the model, then asks whether to save it, and only your `Y` does: see [Your own skills](../guides/skills.md#your-own-skills). A change to a skill goes the same way, whether the agent makes it or you do in the web dashboard. A command in the terminal can still put files into the skills folder, but the agent does not list or load what nobody saved, a skill changed that way drops out of use until you look at it, and one you deleted stays out when something copies it back. The same holds for scripts and scheduled jobs that the agent starts. Commands that write to a skills folder, or that type `/skills save` into a chat window, are also stopped before they run, where that can be seen from the command.

What still gets through:

- **A program that sets out to beat the rule.** The agent runs as you. A program under your account can write `skill-register.json`, turn the setting off for the next start, change Hermes itself, or pretend to be the chat window in which you type `Y`. A window that the agent opens for itself cannot save, but one that it opens on a chat you had before can. Only a separate user account or a virtual machine closes that.
- **Data files inside a skill** (JSON, CSV, office files, pictures, archives, logs, `.env`) and its work folders (`output/`, `cache/`, `__pycache__/`, `node_modules/`, `venv/`). They are not watched, because skills keep results there. A skill that takes its instructions from such a file, or runs a program that lies in such a folder, can be changed through it.
- **Text the agent merely reads.** Any file, web page or document can carry instructions. That is a different risk, and this rule does not touch it.

## Models

Models you add by link are not tested: Local Coworker checks the file and the fit, not what the model was trained to do. Two catalogue entries are labelled by their publisher as uncensored; they are never selected by default.

## Known limits

- Hermes's own installer downloads Python, Node, ffmpeg and a browser, verified against its own lock file. This project pins that installer, not those downloads.
- Building Tandem.cpp and DeskDive runs their build scripts as you.
- The speech engine's Python dependencies have published advisories that cannot be raised without breaking the package. Spoken replies are off by default. See the [Security policy](../about/security-policy.md#known-limits).
- Tested on one machine. Behaviour on other hardware, on Wayland, on macOS or Windows is unknown.

## Reporting a vulnerability

Privately, through the repository's **Security** tab: <https://github.com/AlveeeRahman/local-coworker/security/advisories/new>. Do not open a public issue for anything that could be misused.
