# Skills

A skill is a set of instructions, and sometimes scripts, that the agent loads when a job calls for it: how to review a paper, how to write a product spec, how to fix a bug and prove it is fixed. A skill costs one line of what the agent reads at the start of a chat and nothing more until it is used.

local-coworker brings skills from three places:

| Source | What | Chosen with |
|---|---|---|
| This project | `engineering-loop`, `project-brain`, `agent-reach`; `playwright` and `deskdive` with their tools | Always installed |
| Workflow add-ons | Ponytail (7 skills), Superpowers (15), Humanizer, Caveman, and the Obsidian (7) and advanced-delegation (1) plugins. See [Workflow add-ons](add-ons.md) | The *Workflow add-ons* tool (on by default) |
| Skill packs | Twenty-eight skills in twelve packs, from their own repositories and this one | The *Skill packs* tool and the packs question (all on by default) |

Hermes Agent also has skills of its own.

**[Every skill](../reference/skills.md)** lists all seventy-two that local-coworker can install, with what each does.

## The skills this project adds

| Skill | What it does |
|---|---|
| `engineering-loop` | The default for code work: reproduce the problem, make the change, verify it, and leave the evidence, without waiting for a prompt between steps |
| `project-brain` | Recall and save per-project decisions. See [Project memory](project-memory.md) |
| `playwright` | Web pages and web searches in the agent's own browser. See [Browser and desktop control](browser-and-desktop.md) |
| `deskdive` | The user's own screen, and how to act on it safely. See [Browser and desktop control](browser-and-desktop.md) |
| `agent-reach` | Web research on a budget: search, read at most five pages, verify, save a note. Adapted for Hermes from [Agent-Reach](https://github.com/Panniantong/Agent-Reach) |

### The engineering loop from the terminal

`hermes-loop` runs the engineering loop unattended against a check you supply:

```bash
cd ~/src/my-project
hermes-loop TASK.md ./run-tests.sh
```

`TASK.md` describes what done looks like, and the check must fail until it is done. The check runs first; if it already passes, nothing else happens. Otherwise Hermes gets up to three passes of up to ten minutes each, with the file, terminal and browser tools only, and is told not to commit, push or deploy. After each pass the check runs again (for up to five minutes), and the loop stops as soon as it passes. Every pass and check is logged under `logs/engineering-loops/` in the install folder. Review the changes yourself before you commit them.

## Skill packs

All twelve packs are listed, with their sources and licences, in [Skill packs and plugins](../reference/packs.md).

```bash
local-coworker add skills                           # every pack
local-coworker add skills documents blender         # only these
local-coworker remove skills                        # remove the packs
local-coworker skills list                     # what Hermes sees
```

Each pack is fetched from its own repository at a pinned commit, copied file by file into `skills/upstream/` with its licence and a note of where it came from. Links inside a pack are never followed. Hermes's own optional skills (`hermes-optional`) are copied from the pinned Hermes checkout, so nothing is fetched for them. The pack `included` comes with Local Coworker itself.

!!! note "A skill you already have is left alone"
    If your install already has a skill with the same name as one in a pack, the pack's copy is left out and the installer says where yours is. `local-coworker remove skills` removes only the packs' copies.

### Before you rely on a pack

- `deep-research` and `agent-reach` search the web. That works without a key, through free public search services with a low limit; `local-coworker setup tools` sets up a provider of your own. `deep-research` hands the reading to several workers; with a [small worker model](models.md) they run side by side.
- `local-pdf` reads scans with the document reader (`local-coworker add reader`). Without it, it reads only the text a PDF already holds.
- The `blender` skills need Blender 5.2 or newer. `huggingface` and `machine-learning` work with Python packages that the installer does not add.
- The `documents` skills (Word, PowerPoint, Excel) need LibreOffice, pandoc and poppler for some jobs, and a few Python and npm libraries; the installer adds none of these. `local-coworker dependencies` shows which programs are present, and each skill is told to check first and say what is missing.
- Pack skills load and pass Hermes's skill scanner, but none has yet been used in a real conversation here. The roles below are a design, not a measured result.

Left out on purpose: Hermes's optional `pr-lens` skill, because it runs an npm package at whatever version is newest when it is used, which cannot be pinned.

## One role for each skill

Several skills cover neighbouring ground: some can tidy prose, some can plan, some can look things up. So that they do not compete, each has one job. The installer writes the installed ones into the agent's `SOUL.md` as a "Which skill for which job" section, in the order they should be tried, and rewrites it whenever a pack or plugin is added or removed. The rest of `SOUL.md` is yours.

The full list is in [Skill packs and plugins](../reference/packs.md#which-skill-for-which-job). It comes from `config/skills.json` in the repository.

`local-coworker doctor` warns when two installed skills share a name, because Hermes loads only one of the pair.

## Your own skills

A skill tells the agent what to do, in every chat that uses it. So **a new one comes in one way only**, as in Claude: `skill-creator` writes it with you, you see the whole of it, and you say yes.

1. Say what you want: "Make a skill that turns my meeting notes into a task list." The agent opens `skill-creator`, asks what it needs to know, writes the draft in a work folder and tries it.
2. It hands the draft in. The chat shows you the whole skill, with the text of every file in it, and asks:

    ```text
    Save the skill 'meeting-tasks'? (Draft 3fa2b1c9) Type Y or N.
    ```

3. Type `Y` and press Enter, and it is saved and in use. `N` saves nothing. Anything else saves nothing either and goes to the agent as what you want changed: "shorter, and in German".

Only you can answer: the question comes from the program, not from the model. What is saved is exactly what was shown: when you type `Y`, the program works the skill out once more, and saves nothing when a single character is different. A draft that could not be saved goes back to the agent before you are asked, for example because its header is broken, or because the name on the page is not the name of the folder. The same is checked when you type `/skills save NAME` for a skill that was changed on the disk.

You have an hour to read and answer. After that nothing is saved, the chat says so, and `/skills save ID` shows the draft and asks again. A messaging app gets the skill as a text file, followed by the question.

A change to a skill is asked about in the same way. You see what is taken out and what is put in, and when the page was written anew, the whole new text below that.

After an `N`, or when nobody was there to answer (a one-off `-q` chat, a scheduled job, a change the agent makes by itself after a chat), the draft is kept. `/skills pending` lists the drafts, `/skills save ID` shows one and asks again, `/skills show ID` only shows it, and `/skills reject ID` throws it away. A draft of more than 240,000 characters is too long for one message: read it with `/skills show ID`, page by page, then type `/skills save ID` and answer the question. Where nobody can be asked, `/skills save ID` saves nothing and tells you to type it in a chat.

Characters that a screen would hide are written out, such as `\u202e`. A picture or another file that is not text is named with its size. Below the drafts, `/skills pending` lists the skills that lie in a skills folder and are **not in use**.

| What happened | What the agent does with it | How to put it to use |
|---|---|---|
| A command, a program or you put a new folder in `skills/` | Does not list or load it | "Check the skill `NAME` in my skills folder with skill-creator and hand it in", then `Y` |
| A skill in use was changed by something other than Hermes | Stops using it | `/skills save NAME` shows it as it is now, and asks Y or N |
| The agent wants to change a skill | Shows you the change and asks. A change it makes by itself after a chat waits as a draft | `Y`, or `/skills save ID` |
| You edit a skill outside a chat, in the web dashboard | Goes on using the old text. Yours is kept as a draft, and the page tells you its ID | `/skills save ID` in a chat, which shows it and asks Y or N |
| You deleted a skill, and something put it back | Does not use it, also when it once came with the installer | `/skills save NAME` shows it and asks whether to bring it back |
| A file in `skill-bundles/`, which loads several skills with one command, is new or changed | Does not offer it | `/skills save NAME`. One you make yourself with `local-coworker bundles create` is in use at once |
| The installer placed or updated one of its own skills, a pack or a plugin | Uses it, unless something else changed it since | Nothing to do |

How it works: `skill-register.json` in the install folder holds a checksum of every skill that was installed or saved. A skill without one is not in the agent's list and does not load. When an install gets the register, everything it has by then is taken over: skills and bundles, in every profile, and in the folders that `skills.external_dirs`, `skills.create_dir` and `skills.trusted_project_dirs` name. The register also remembers what you deleted, uninstalled or removed. If the register is lost, no skill of yours is in use until you restore it from `backups/` or save the skills again; `local-coworker refresh` brings back the installer's own.

Two kinds of files are left out of the checksum, because skills keep their results there: data (JSON, CSV, office files, pictures, archives, logs, `.env`), and everything in folders such as `output/`, `cache/`, `node_modules/` and `venv/`. A skill that writes a `.txt` or `.html` file should write it to its `output/` folder; anywhere else it counts as a change. A later change to such a file is not noticed, and the names of what lies there are shown when you save.

The rule holds in every profile of an install. A profile or a backup that comes from somewhere else does not bring its own list of saved skills. Its skills wait until you save them here: `/skills pending` lists them, and `/skills save NAME` shows one and asks. The agent cannot import a backup, and it cannot bring back a skill that you deleted: not by undoing the deletion, and not by copying the folder back. Undoing a change to one skill touches that skill only. (`local-coworker rollback` is something else: it puts this install back as it was, saved skills included. Only you can start it.)

`local-coworker refresh` and `update` put Hermes's own skills to use only when they are, file for file, those of the pinned Hermes version with Local Coworker's patches. A file that something else put between them stays out of use.

This stops commands, downloads and mistakes. It is not a lock against a program that sets out to beat it: the agent works under your user account, and a program under your account can write the register too. What still gets through is listed under [Security](../concepts/security.md#skills-and-plugins).

`local-coworker config set skills.saved_only false` turns the rule off, from the next start. Local Coworker does not touch your own skills: `local-coworker uninstall` keeps them, and a pack never replaces a skill of the same name.

### Skills you use in Claude Code

Claude Code and Hermes read the same kind of skill: a folder with a `SKILL.md`. There are two ways to use yours here.

**Copy one**, and the original stays as it is:

```bash
cp -r ~/.claude/skills/my-skill INSTALL-FOLDER/skills/
```

Then have it checked and save it, as in the first row of the table above.

**Or point Hermes at the whole folder**, and both programs share it:

```bash
local-coworker config set skills.external_dirs '["~/.claude/skills"]'
local-coworker skills list        # yours are marked "external"
```

Shared means shared: when you accept a change the agent made to a skill (`/skills pending`), it is written to the file in `~/.claude/skills`, and Claude Code sees it too. To undo the setting, set the list to `'[]'`.

Either way they are listed when you type `/`, each as a command of its own, from the next chat on.

- **Skills in a Claude Code plugin** are in the plugin's own folder. Copy the skill's folder into `~/.claude/skills`, or add the folder above it to the list.
- **Same name twice:** the one in the install folder is used, not yours. To use yours, give it another name.
- **Tool names:** a skill that says `Read`, `Edit`, `Bash` or `Task` means what Hermes calls `read_file`, `patch`, `terminal` and `delegate_task`. Models usually work that out. If one does not, say it in the skill.
- **Look before you share an install:** a skill can hold your name, paths and keys. A copy of the folder takes them along, and a cloud model reads the text of each skill it uses.

## Related

- [Extra plugins](plugins.md), which act on every turn rather than when called.
- [Security model](../concepts/security.md#skills-and-plugins): what a pinned pack does and does not promise.
