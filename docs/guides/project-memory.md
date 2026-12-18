# Project memory

Project memory keeps notes for each project as plain Markdown files, recalls the relevant ones at the start of each turn, and saves decisions when you ask. It is Project Brain, a plugin and a skill that ship with local-coworker. It is on by default.

## How it works

```mermaid
flowchart LR
    Q["Your message"] --> R["Project Brain<br/>searches this project's notes"]
    R --> M["Model sees the best few<br/>excerpts with your message"]
    M --> A["Answer"]
    A -. "when you ask it to remember" .-> W["New note in<br/>ObsidianVault/Projects/&lt;project&gt;/"]
```

- **One folder per project.** Notes live in `ObsidianVault/Projects/` in the install folder, one subfolder per project. The project is the git repository you start `coworker` in; all worktrees of a repository share one folder. Outside a repository, the folder you are in is the project.
- **Recall is local.** Before each turn, the plugin searches that project's notes with SQLite full-text search and puts the best few excerpts in front of the model. Nothing leaves your machine for this.
- **Notes are plain Markdown.** Open the vault in Obsidian or any editor. Edit, move or delete notes as you like.

## Using it

Ask in plain words:

- `Remember that we chose SQLite for the cache, because it needs no server and the data fits in memory`
- `What did we decide about the cache?`
- `Save a handoff note: the parser is done, the CLI flags are not`

The agent is told to save verified decisions and resumable handoffs, not raw chat, routine progress or secrets.

## From the terminal

The same store is available as a command:

```bash
hermes-brain path                                   # this project's notes folder
hermes-brain search 'cache SQLite'                  # matching excerpts
hermes-brain remember 'Cache uses SQLite' 'Chosen because it needs no server. Revisit if data outgrows memory.'
```

Run it from inside the project.

## What it keeps out

- **Anything shaped like a secret.** A note containing a private key, an API key or token, or a line such as `password = ...` is refused when saving and skipped when recalling.
- **Topics you exclude.** Put one regular expression per line in `project-brain-exclude.txt` in the install folder. Notes matching any of them are neither saved nor recalled.
- **Links.** Project Brain does not follow symbolic links in the vault.

Notes larger than 64 KB are skipped, and at most 256 notes per project are searched.

## Turning it off

Choose against *Project memory* in the installer. Project memory is Hermes's memory provider in this setup; to switch provider, use Hermes's own memory settings. Your notes stay in `ObsidianVault/` either way, and `kit uninstall` keeps them.

## Related

- The `obsidian` plugin, installed with the add-ons, gives the agent general read and write access to the vault for notes that are not tied to one project.
- [Files and folders](../reference/files-and-folders.md).
