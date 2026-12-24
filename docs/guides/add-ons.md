# Workflow add-ons

The add-ons are working habits from other projects, installed together by the *Workflow add-ons* tool. It is on by default.

```bash
local-coworker add addons        # install them, or install any that are missing
```

There is no `local-coworker remove addons`. To turn one off, remove it from `plugins.enabled` in `config.yaml`, or delete its folder.

| Add-on | Kind | What it gives the agent | From |
|---|---|---|---|
| **Ponytail** | Plugin, 7 skills | A "lazy senior developer" mode, only in chats where you ask for it: the smallest change that solves the task, and replies you can read once. Plus review, audit and pull-request skills, each also a slash command (`/ponytail-review` and so on) | [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) v5.4.0, MIT |
| **Superpowers** | Plugin, 15 skills | Disciplined development workflows: brainstorming, plans, test-driven development, systematic debugging, verification before claiming done, code review, worktrees | [obra/superpowers](https://github.com/obra/superpowers) v7.1.0, MIT |
| **Humanizer** | Skill | Rewrites AI-sounding prose. Installed as `humanizer-upstream`, because Hermes ships its own `humanizer` | [blader/humanizer](https://github.com/blader/humanizer) v5.0.0, MIT |
| **Caveman** | Skill | A terse answering voice, on until you turn it off | [JuliusBrussee/caveman](https://github.com/JuliusBrussee/caveman) v5.1.0, Apache-2.0 |
| **advanced-delegation** | Hermes plugin, 1 skill | The swarm's model routes: which model a worker runs on. Local Coworker fills them in when a worker model is installed, with `swarm`, the small worker, as the usual one. See [Models](models.md) | Hermes's official plugins, MIT |
| **obsidian** | Plugin, 7 skills | Working with the notes vault: Obsidian Markdown, Bases, Canvas, the Obsidian CLI, Sync and Publish, web clipping, templates | [obsidianmd/obsidian-skills](https://github.com/obsidianmd/obsidian-skills), MIT |

Every skill in them, with what it does: [Every skill](../reference/skills.md).

## What was changed

- **Ponytail:** as it comes, it adds its rules to every chat by itself, and its switch counts for all chats at once. With our patch (`patches/ponytail/`) it comes in only where you ask: `/ponytail` (or `/ponytail lite`, `full`, `ultra`) turns it on for that chat, "Use Ponytail for this" in your message does it for a job, and `/ponytail off` or "stop ponytail" ends it. The model cannot load a Ponytail skill unless you wrote the name. A copy you changed yourself is left as it is.
- **Superpowers:** in `systematic-debugging`, an example that printed the whole environment, and so any keys in it, is replaced with a line that checks variable names only.
- **Humanizer:** renamed to `humanizer-upstream`.
- Nothing else. Ponytail and Superpowers are installed as plugins that may not replace Hermes's own tools (`allow_tool_override: false`).

## How they are installed

Ponytail, Superpowers, Humanizer and Caveman are fetched at pinned commits, assembled beside the install, and moved in with one rename, so an interrupted run never leaves half an add-on behind. Each keeps its licence and an `UPSTREAM.md` naming the repository, tag and commit. Ponytail and Superpowers go to `plugins/`; Humanizer and Caveman to `skills/upstream/`. The two Hermes plugins are installed by Hermes's own plugin installer at pinned commits.

## How they fit with the other skills

Several add-on skills overlap with others: Ponytail, Superpowers and the `engineering-loop` all touch code work. The skill map gives each one role, for example `engineering-loop` as the default for code, Ponytail only when you ask for it by name, and Superpowers' `systematic-debugging` when a bug resists the direct approach. See [Which skill for which job](../reference/packs.md#which-skill-for-which-job).
