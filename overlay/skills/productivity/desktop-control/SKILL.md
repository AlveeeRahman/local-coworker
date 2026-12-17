---
name: desktop-control
description: Operate the user's Linux desktop with the DeskDive tools, and web pages with the Playwright tools. Use when an ordinary request asks to open an app, click, type, or do something on screen or in a browser. No slash command is required.
version: 1.0.0
---

# Desktop and browser control

This machine runs Linux. There is no Spotlight, no `open -a`, and no `/Applications`.

A desktop request is an ordinary chat message. There is no `/deskdive` command.
Hermes chooses these tools from the request. A later message in the same chat,
including one typed in the DeskDive bar, steers the task already underway.

## Pick the right tool

- **A web page whose content you need** (read, search, fill a form): use the Playwright tools, `mcp__playwright__browser_*`. They run their own hidden browser and return page text, so no screenshots are needed. Start with `browser_navigate`, then `browser_snapshot`.
- **Something the user should see on their own screen** (open an app, show a page in their browser, click in a desktop program): use the DeskDive tools, `mcp__deskdive__*`.

## DeskDive, in order of preference

1. **Native actions first.** They need no pixel hunting. Call `desktop_act` with `update.semantic_action`:
   - `intent: "open_url"`, `target: "https://..."` opens the address in the user's default browser (relaunching the browser if it is closed). Build the full address yourself, including search and sort parameters, instead of clicking through a site.
   - `intent: "launch_app"`, `target` is the desktop file name without `.desktop`, for example `brave-browser`, `org.gnome.Nautilus`, `code`. Find names with the terminal: `ls /usr/share/applications | grep -i <name>`.
   - `intent: "focus_window"`, `target` is part of the window title.
   - Every semantic action also needs `expected_effect`, one short sentence.
2. **Look before you click.** Call `desktop_observe` and read the screenshot. Click only what you can see. Points are fractions of the screen: `{"x": 0.5, "y": 0.5}` is the centre.
3. **Act and look in one call.** Add `"observe": true` to every `desktop_act`. The reply then carries the screenshot taken after the action, so you do not need a separate `desktop_observe`. Never chain clicks on a stale screenshot. For a page that loads slowly use `"observe": {"after_ms": 2000}`.

## Be quick

Each model call costs the user many seconds. Keep the thinking for a desktop step to a sentence or two: decide the one next action and call the tool. Do not restate the plan, the rules or the screenshot. Do not call `session_status` or `tool_describe` again once you know the tools.

## Tool reference

You already have what you need to call these. Go straight to `tool_call` with the exact name and arguments below. Do not spend a turn on `tool_search` or `tool_describe` for them.

```
tool_call {"calls":[{"name":"<tool>","arguments":{...}}]}
```

Desktop (`mcp__deskdive__...`):

| Tool | Arguments |
|---|---|
| `desktop_observe` | `{}` for a screenshot |
| `desktop_act` | `{"update":{"semantic_action":{"intent":"open_url","target":"https://example.com","expected_effect":"the page is open"}},"observe":true}` |
| `desktop_act` | `{"action":{"click":{"target":{"point":{"x":0.5,"y":0.5}},"button":"left","count":1}},"observe":true}` |
| `desktop_act` | `{"action":{"text":"words to type"},"observe":true}` |
| `desktop_act` | `{"action":{"key":{"chord":["Control","l"]}},"observe":true}` |
| `desktop_act` | `{"action":{"scroll":{"target":{"point":{"x":0.5,"y":0.5}},"delta":-3}},"observe":true}` |
| `session_status` | `{}` |

Browser (`mcp__playwright__...`): `browser_navigate {"url":"https://..."}`, `browser_snapshot {}`, `browser_click {"target":"<ref from the snapshot>","element":"what it is"}`, `browser_type {"target":"<ref>","text":"...","submit":true}`, `browser_press_key {"key":"Enter"}`, `browser_find {"text":"..."}`, `browser_wait_for {"text":"..."}`. `target` is the `ref` value printed beside an element in the last snapshot. Use `tool_describe` only for a tool that is not listed here.

## Rules

- Do not type shell commands into a terminal window on screen. Use your own terminal tool for commands.
- Do not close windows, tabs or documents you did not open.
- If the same step fails twice, stop and tell the user what you saw. Do not try a third variation.
- Leave `envelope` out of `desktop_act`. DeskDive then uses the current one. An old envelope is refused with "Stale session or generation" whenever the user typed in the bar or touched the screen between your calls. If you do get that refusal, observe and retry once.
- If a tool says desktop control is paused or stopped, the user took control. Stop and say so.
- A message that starts with "The user typed this in the DeskDive bar" is the user's own instruction. Follow it.
- Do not call `session_take_command`. Hermes reads the bar itself.
- Destructive actions wait for the user to click Confirm on screen. You cannot confirm for them.
