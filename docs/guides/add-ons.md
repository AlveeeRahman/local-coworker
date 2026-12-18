# Workflow add-ons

The add-ons are working habits from other projects, installed together by the *Workflow add-ons* tool. It is on by default.

```bash
kit add addons        # install them, or install any that are missing
```

There is no `kit remove addons`. To turn one off, remove it from `plugins.enabled` in `config.yaml`, or delete its folder.

| Add-on | Kind | What it gives the agent | From |
|---|---|---|---|
| **Ponytail** | Plugin, 7 skills | An always-on "lazy senior developer" mode: the smallest change that solves the task, and replies you can read once. Plus review, audit and pull-request skills, each also a slash command (`/ponytail-review` and so on) | [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) v5.4.0, MIT |
| **Superpowers** | Plugin, 15 skills | Disciplined development workflows: brainstorming, plans, test-driven development, systematic debugging, verification before claiming done, code review, worktrees | [obra/superpowers](https://github.com/obra/superpowers) v7.1.0, MIT |
| **Humanizer** | Skill | Rewrites AI-sounding prose. Installed as `humanizer-upstream`, because Hermes ships its own `humanizer` | [blader/humanizer](https://github.com/blader/humanizer) v5.0.0, MIT |
| **Caveman** | Skill | A terse answering voice, on until you turn it off | [JuliusBrussee/caveman](https://github.com/JuliusBrussee/caveman) v5.1.0, MIT |
| **advanced-delegation** | Hermes plugin, 1 skill | Named model routes for helper agents, which the kit fills in when a worker model is installed | Hermes's official plugins, MIT |
| **obsidian** | Hermes plugin, 7 skills | Working with the notes vault: Obsidian Markdown, Bases, Canvas, the Obsidian CLI, Sync and Publish, web clipping, templates | [obsidianmd/obsidian-skills](https://github.com/obsidianmd/obsidian-skills), MIT |
| **agent-importers** | Hermes plugin | `coworker import-agent`: brings an OpenClaw, Claude Code, Codex CLI, Cursor or Grok Bot setup across. Instructions become memory entries, permission rules become allow and deny lists, MCP servers and skills are copied. It previews first and never imports API keys | Hermes's official plugins, MIT |

Every skill in them, with what it does: [Every skill](../reference/skills.md).

## What was changed

- **Superpowers:** in `systematic-debugging`, an example that printed the whole environment, and so any keys in it, is replaced with a line that checks variable names only.
- **Humanizer:** renamed to `humanizer-upstream`.
- Nothing else. Ponytail and Superpowers are installed as plugins that may not replace Hermes's own tools (`allow_tool_override: false`).

## How they are installed

Ponytail, Superpowers, Humanizer and Caveman are fetched at pinned commits, assembled beside the install, and moved in with one rename, so an interrupted run never leaves half an add-on behind. Each keeps its licence and an `UPSTREAM.md` naming the repository, tag and commit. Ponytail and Superpowers go to `plugins/`; Humanizer and Caveman to `skills/upstream/`. The three Hermes plugins are installed by Hermes's own plugin installer at pinned commits.

## How they fit with the other skills

Several add-on skills overlap with others: Ponytail, Superpowers and the `engineering-loop` all touch code work. The skill map gives each one role, for example `engineering-loop` as the default for code, Ponytail when the smallest change is wanted, and Superpowers' `systematic-debugging` when a bug resists the direct approach. See [Which skill for which job](../reference/packs.md#which-skill-for-which-job).
