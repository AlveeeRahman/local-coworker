---
name: deskdive
description: "Computer use: see and operate the user's own screen. Use when a request asks to open an app, click, type, or do something on screen, says computer use or DeskDive, or when the user types /deskdive or /computer-use. For reading or searching web pages use the playwright skill."
version: 2.0.0
metadata:
  hermes:
    requires_model: [tools, vision]
---

# Desktop control with DeskDive

`/deskdive <what to do>`, "computer use" and an ordinary request ("open the calculator") all mean: act on
the user's own screen, with the `mcp__deskdive__*` tools only. A later message in the same chat,
including one typed in the DeskDive bar, steers the task already underway.

When the user names an app or says "on my screen", working in that app is part of the request. Do not
replace it with a file you write or a command you run, even when the result would be the same.

This machine runs Linux. There is no Spotlight, no `open -a`, and no `/Applications`.

If the job is to read, search or fill in web pages, use the `playwright` skill. Use DeskDive for a
web page only when the user wants it in their own browser, with their own logins.

## In order of preference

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

Go straight to `tool_call` with the exact name and arguments below. Do not spend a turn on `tool_search` or `tool_describe` for them. Send one call at a time.

```
tool_call {"calls":[{"name":"<tool>","arguments":{...}}]}
```

| Tool (`mcp__deskdive__...`) | Arguments |
|---|---|
| `desktop_observe` | `{}` for a screenshot |
| `desktop_act` | `{"update":{"semantic_action":{"intent":"open_url","target":"https://example.com","expected_effect":"the page is open"}},"observe":true}` |
| `desktop_act` | `{"action":{"click":{"target":{"point":{"x":0.5,"y":0.5}},"button":"left","count":1}},"observe":true}` |
| `desktop_act` | `{"action":{"text":"words to type"},"observe":true}` |
| `desktop_act` | `{"action":{"key":{"chord":["Control","l"]}},"observe":true}` |
| `desktop_act` | `{"action":{"scroll":{"target":{"point":{"x":0.5,"y":0.5}},"delta":-3}},"observe":true}` |
| `session_status` | `{}` |

## Rules

- Do not type shell commands into a terminal window on screen. Use your own terminal tool for commands.
- Do not close windows, tabs or documents you did not open.
- If the same step fails twice, stop and tell the user what you saw. Do not try a third variation.
- Leave `envelope` out of `desktop_act`. DeskDive then uses the current one. An old envelope is refused with "Stale session or generation" whenever the user typed in the bar or touched the screen between your calls. If you do get that refusal, observe and retry once.
- If a tool says desktop control is paused or stopped, the user took control. Stop and say so.
- A message that starts with "The user typed this in the DeskDive bar" is the user's own instruction. Follow it.
- Do not call `session_take_command`. Hermes reads the bar itself.
- Destructive actions wait for the user to click Confirm on screen. You cannot confirm for them.
