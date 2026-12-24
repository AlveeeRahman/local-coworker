# Every skill

Every skill local-coworker can install, by where it comes from. The descriptions are short summaries; each skill's own `SKILL.md` is the full text. `local-coworker skills list` shows the ones your install has.

| Source | Skills | Installed with | On by default |
|---|---|---|---|
| [This project](#this-project) | 5 | Always; `playwright` and `deskdive` with their tools | Yes |
| [Ponytail](#ponytail) | 7 | Workflow add-ons | Yes |
| [Superpowers](#superpowers) | 15 | Workflow add-ons | Yes |
| [Humanizer and Caveman](#humanizer-and-caveman) | 2 | Workflow add-ons | Yes |
| [Obsidian plugin](#obsidian-plugin) | 7 | Workflow add-ons | Yes |
| [advanced-delegation plugin](#advanced-delegation-plugin) | 1 | Workflow add-ons | Yes |
| [Skill packs](#skill-packs) | 28 | Skill packs | Yes, all twelve packs |
| [Extra plugins](#extra-plugins) | 7 | Extra plugins | No |

Hermes Agent also ships skills of its own, which Hermes's documentation describes. When a pack skill has the same name as one already in your install, the pack's copy is left out.

Several skills cover neighbouring ground. [Which skill for which job](packs.md#which-skill-for-which-job) gives each one role, and Local Coworker writes the installed part of that list into the agent's `SOUL.md`.

## This project

Ship in the repository. Each is loaded when a request needs it or you type its command.

| Skill | What it does |
|---|---|
| `engineering-loop` | The default for code work: reproduce, change, verify, leave evidence, without stopping between steps. `hermes-loop` runs it unattended against a check. See [Skills](../guides/skills.md#the-engineering-loop-from-the-terminal) |
| `project-brain` | Recall and save per-project decisions and handoffs. See [Project memory](../guides/project-memory.md) |
| `agent-reach` | Web research on a budget: search, read at most five pages, verify with a second search, save findings to the vault. Adapted from [Agent-Reach](https://github.com/Panniantong/Agent-Reach) |
| `playwright` | Web pages and web searches: the exact tool arguments, and what to do when a site turns the browser away. See [Browser and desktop control](../guides/browser-and-desktop.md) |
| `deskdive` | The user's own screen, also when you say "computer use": the exact tool arguments and the safety rules. See [DeskDive integration](../concepts/deskdive.md#the-hermes-side-the-deskdive-skill) |

## Ponytail

[Ponytail](https://github.com/DietrichGebert/ponytail) v5.4.0 by Dietrich Gebert, MIT. A Hermes plugin with a "lazy senior developer" mode, and a slash command for each skill. It is off until you ask for it: type `/ponytail`, or write its name in your message. That counts for that chat only, and `/ponytail off` ends it.

| Skill | What it does |
|---|---|
| `ponytail` | The smallest change that fully solves the task, explained in a reply you can read once. Also used when you say "simplest", "yagni" or complain of over-engineering |
| `ponytail-review` | Reviews a change: correctness, safety, behaviour under load, tests for risky code, speed, and whether every line is needed |
| `ponytail-audit` | A one-shot quality audit of a whole repository, ranked, changing nothing |
| `ponytail-debt` | Lists every `shortcut:` comment as a ledger of deferred work |
| `ponytail-gain` | Shows Ponytail's measured savings from its benchmark |
| `ponytail-help` | Quick reference for Ponytail's levels, skills and commands |
| `ponytail-task-to-pr` | Turns a task into a GitHub pull request and reviews and fixes it in rounds. It pushes and comments on GitHub, so use it only when you mean that |

## Superpowers

[Superpowers](https://github.com/obra/superpowers) v7.1.0 by obra, MIT. A Hermes plugin with a set of disciplined development workflows. One change here: an example in `systematic-debugging` that printed the whole environment, keys included, is replaced with a line that checks variable names only.

| Skill | What it does |
|---|---|
| `using-superpowers` | How to find and use the other skills |
| `brainstorming` | Shape an idea into a design before building anything |
| `writing-plans` | Turn a spec into a step-by-step implementation plan |
| `executing-plans` | Carry out a plan yourself, step by step |
| `subagent-driven-development` | Carry out a plan's independent tasks with helper agents |
| `dispatching-parallel-agents` | Split two or more independent tasks across parallel agents |
| `test-driven-development` | Write the failing test first, then the code |
| `systematic-debugging` | Find a bug's root cause before proposing a fix |
| `verification-before-completion` | Run the checks and read their output before claiming work is done |
| `requesting-code-review` | Ask for a review before merging |
| `receiving-code-review` | Weigh review feedback with evidence instead of agreeing by reflex |
| `using-git-worktrees` | Work in an isolated worktree |
| `finishing-a-development-branch` | Decide how to merge, clean up and close a finished branch |
| `writing-skills` | Write and test new skills |
| `diagnosing-superpowers` | Work out why a Superpowers session went wrong, and build a bug report |

## Humanizer and Caveman

| Skill | What it does | From |
|---|---|---|
| `humanizer-upstream` | Rewrites AI-sounding prose so it reads like the writer, without changing what it says. Renamed from `humanizer` because Hermes ships a skill of that name | [Humanizer](https://github.com/blader/humanizer) v5.0.0 by blader, MIT |
| `caveman` | A terse voice: the answer first, no filler, every technical fact kept. On until you say "stop caveman" or "normal mode" | [Caveman](https://github.com/JuliusBrussee/caveman) v5.1.0 by Julius Brussee, Apache-2.0 |

## Obsidian plugin

The `obsidian` plugin from Obsidian's [obsidian-skills](https://github.com/obsidianmd/obsidian-skills), MIT, installed through Hermes's plugin installer. General work with the `ObsidianVault` notes, beside [project memory](../guides/project-memory.md).

| Skill | What it does |
|---|---|
| `obsidian-markdown` | Obsidian-flavoured Markdown: wikilinks, embeds, callouts, properties |
| `obsidian-cli` | Read, create, search and manage notes through the Obsidian command line. Needs the Obsidian app open with its CLI turned on |
| `obsidian-bases` | Database-like views of notes (`.base` files): tables, cards, filters, formulas |
| `json-canvas` | Canvas files (`.canvas`): mind maps, flowcharts, boards |
| `obsidian-headless` | Obsidian Sync and Publish from the command line, without the app |
| `defuddle` | Clean Markdown from a web page, with the Defuddle CLI |
| `knap` | Notes generated from templates and data, with the Knap CLI |

Some of these call programs (`obsidian`, `ob`, `defuddle`, `knap`) that the installer does not add; the skill says what it needs.

## advanced-delegation plugin

Hermes's official `advanced-delegation` plugin, MIT. It lets the agent pick a named model route for each helper agent; Local Coworker sets up those routes when a worker model is installed (see [Roles](../guides/models.md#roles-which-model-does-what)).

| Skill | What it does |
|---|---|
| `model-routing` | Send each helper task to the cheapest route that passes, keeping a local record of outcomes |

The plugin itself gives the swarm its routes: `delegate_task` can name the model a worker runs on. `/delegation` shows the routes and switches between them. To bring skills from Claude Code, see [Skills you use in Claude Code](../guides/skills.md#skills-you-use-in-claude-code).

## Skill packs

Fetched from their own repositories at pinned commits, or copied from this one, into `skills/upstream/`. Sources and licences: [Skill packs and plugins](packs.md#skill-packs).

| Skill | Pack | What it does |
|---|---|---|
| `doublecheck` | `doublecheck` | Takes the claims out of an answer or a draft, looks each one up and gives a source to open. Needs web search |
| `research-hound` | `research-hound` | Literature review, citation checks, claim audits, scientific writing checklists and rubric scoring |
| `skill-vision` | `skill-vision` | Validates, tests and scores agent skills: format, scripts, quality, security, size |
| `agent-oracle` | `agent-oracle` | Designs multi-agent and long-running agent systems: how many agents, which topology, what stops the loop, evaluations |
| `llm-wiki` | `hermes-optional` | Builds and queries an interlinked Markdown knowledge base |
| `research-paper-writing` | `hermes-optional` | Writes a machine-learning conference paper, from experiments to submission |
| `grill-me` | `hermes-optional` | Questions you about a plan until its open decisions are settled, before any code |
| `ast-grep` | `hermes-optional` | Searches and rewrites code by its structure across many files |
| `docx` | `documents` | Creates, reads and edits Word documents |
| `pptx` | `documents` | Creates, reads and edits PowerPoint presentations |
| `xlsx` | `documents` | Creates, reads and edits spreadsheets, including CSV |
| `skill-creator` | `builders` | Writes a skill, tries it out and improves it |
| `mcp-builder` | `builders` | Writes an MCP server in Python or TypeScript, which gives an agent new tools |
| `agent-workflow-designer` | `agent-engineering` | Plans a workflow for several agents: in a row, side by side, with a router or a reviewer, and what each hands over |
| `skill-tester` | `agent-engineering` | Checks a skill's structure, runs its scripts and grades it |
| `mcp-server-builder` | `agent-engineering` | Makes an MCP server from an OpenAPI file |
| `blender-core` | `blender` | Runs Python in Blender, inspects a file, and plans a project from first shapes to the finished model |
| `blender-character-rigging` | `blender` | Skeletons, inverse kinematics, weights and stress poses |
| `blender-animation` | `blender` | Keyframes, motion capture onto another skeleton, walk cycles |
| `blender-export-pipelines` | `blender` | Export to Unity, Unreal, Godot, Roblox and the web, checked by reading the file back |
| `threejs-animation` | `threejs` | Moving 3D on a web page with Three.js or React Three Fiber |
| `security-best-practices` | `security-review` | Reviews Python, JavaScript or Go code for security, with a page of rules for each of ten kinds of project, such as Django, Flask, FastAPI, Express, Next.js, React and Vue |
| `deep-research` | `included` | A long report with sources: workers read side by side, the main model checks and writes. Needs web search |
| `hall-hunter` | `included` | Looks for claims that are not true in a document, a README or an answer, and proves each finding |
| `huggingface` | `included` | Finding, running, fine-tuning and publishing models from the Hugging Face Hub |
| `local-pdf` | `included` | Reads PDFs and scans on this machine, with OCR for text, tables and formulas |
| `long-run-ops` | `included` | Checks that a long job is really moving, and restarts it without losing work |
| `machine-learning` | `included` | Predicting, grouping and forecasting from data with scikit-learn, Transformers and TimesFM |

Skills written for another program carry a note the installer adds: which tools to use on Hermes, and to check for a program before relying on it. Hermes's optional `pr-lens` skill is left out on purpose, because it runs an npm package at whatever version is newest.

## Extra plugins

Off unless chosen. See [Extra plugins](../guides/plugins.md).

| Skill | Plugin | What it does |
|---|---|---|
| `security-audit` | `hermes-security` | Audits a repository for security flaws |
| `security-diff-review` | `hermes-security` | Reviews a change for security flaws |
| `threat-model` | `hermes-security` | Maps security boundaries and assumptions |
| `define-security-policy` | `hermes-security` | Defines or reviews a repository's security policy |
| `validate-finding` | `hermes-security` | Assesses a reported finding |
| `fix-finding` | `hermes-security` | Fixes a finding, when asked to |
| `verify-fix` | `hermes-security` | Verifies a security fix, when asked to |

`bubblewrap` has no skills: it changes where commands run.
