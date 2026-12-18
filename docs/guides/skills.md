# Skills

A skill is a set of instructions, and sometimes scripts, that the agent loads when a job calls for it: how to review a paper, how to write a product spec, how to fix a bug and prove it is fixed. A skill costs one line of what the agent reads at the start of a chat and nothing more until it is used.

local-coworker brings skills from three places:

| Source | What | Chosen with |
|---|---|---|
| This project | `engineering-loop`, `project-brain`, `desktop-control`, `agent-reach` | Always installed |
| Workflow add-ons | Ponytail (7 skills), Superpowers (15), Humanizer, Caveman, and the Obsidian (7) and advanced-delegation (1) plugins. See [Workflow add-ons](add-ons.md) | The *Workflow add-ons* tool (on by default) |
| Skill packs | Nineteen skills in nine packs, from their own repositories | The *Skill packs* tool and the packs question (all on by default) |

Hermes Agent also has skills of its own.

**[Every skill](../reference/skills.md)** lists all sixty-four that local-coworker can install, with what each does.

## The skills this project adds

| Skill | What it does |
|---|---|
| `engineering-loop` | The default for code work: reproduce the problem, make the change, verify it, and leave the evidence, without waiting for a prompt between steps |
| `project-brain` | Recall and save per-project decisions. See [Project memory](project-memory.md) |
| `desktop-control` | When to use the browser or the desktop, and how to act on the desktop safely. See [Browser and desktop control](browser-and-desktop.md) |
| `agent-reach` | Web research on a budget: search, read at most five pages, verify, save a note. Adapted for Hermes from [Agent-Reach](https://github.com/Panniantong/Agent-Reach) |

### The engineering loop from the terminal

`hermes-loop` runs the engineering loop unattended against a check you supply:

```bash
cd ~/src/my-project
hermes-loop TASK.md ./run-tests.sh
```

`TASK.md` describes what done looks like, and the check must fail until it is done. The check runs first; if it already passes, nothing else happens. Otherwise Hermes gets up to three passes of up to ten minutes each, with the file, terminal and browser tools only, and is told not to commit, push or deploy. After each pass the check runs again (for up to five minutes), and the loop stops as soon as it passes. Every pass and check is logged under `logs/engineering-loops/` in the install folder. Review the changes yourself before you commit them.

## Skill packs

All nine packs are listed, with their sources and licences, in [Skill packs and plugins](../reference/packs.md).

```bash
kit add skills                           # every pack
kit add skills doublecheck pm-ba         # only these
kit remove skills                        # remove the packs
coworker skills list                     # what Hermes sees
```

Each pack is fetched from its own repository at a pinned commit, copied file by file into `skills/upstream/` with its licence and a note of where it came from. Links inside a pack are never followed. Hermes's own optional skills (`hermes-optional`) are copied from the pinned Hermes checkout, so nothing is fetched for them.

!!! note "A skill you already have is left alone"
    If your install already has a skill with the same name as one in a pack, the pack's copy is left out and the installer says where yours is. `kit remove skills` removes only the packs' copies.

### Before you rely on a pack

- `doublecheck`, `market-research` and `agent-reach` need Hermes's web search to be set up.
- The `documents` skills (Word, PowerPoint, Excel) need LibreOffice, pandoc and poppler for some jobs, and a few Python and npm libraries; the installer adds none of these. `kit deps` shows which programs are present, and each skill is told to check first and say what is missing.
- The `pm-ba` skills were written for claude.ai; the installer adds a short note to each on running under Hermes.
- Pack skills load and pass Hermes's skill scanner, but none has yet been used in a real conversation here. The roles below are a design, not a measured result.

Left out on purpose: Hermes's optional `pr-lens` skill, because it runs an npm package at whatever version is newest when it is used, which cannot be pinned.

## One role for each skill

Several skills cover neighbouring ground: three can tidy prose, three can plan, five can look things up. So that they do not compete, each has one job. `kit` writes the installed ones into the agent's `SOUL.md` as a "Which skill for which job" section, in the order they should be tried, and rewrites it whenever a pack or plugin is added or removed. The rest of `SOUL.md` is yours.

The full list is in [Skill packs and plugins](../reference/packs.md#which-skill-for-which-job). It comes from `catalog/skill-map.json` in the repository.

`kit doctor` warns when two installed skills share a name, because Hermes loads only one of the pair.

## Your own skills

Put your own skills in the install folder's `skills/` directory, as Hermes's documentation describes. The kit does not touch them: `kit uninstall` keeps them, and a pack never replaces a skill of the same name.

## Related

- [Extra plugins](plugins.md), which act on every turn rather than when called.
- [Security model](../concepts/security.md#skills-and-plugins): what a pinned pack does and does not promise.
