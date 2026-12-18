# Browser and desktop control

The agent has two ways to act outside the terminal. The **browser tool** reads and works with web pages in a hidden browser. **Desktop control** moves the mouse, types and reads the screen of your real desktop. This page is about turning them on and using them; [How browser and desktop work together](../desktop-and-browser.md) explains the design and the measurements behind it.

| | Browser | Desktop control |
|---|---|---|
| Program | Playwright MCP 0.0.87, by Microsoft | DeskDive, by lymvista, with three patches |
| On by default | Yes | No |
| Needs | A browser on the machine | A graphical session (X11 tested) and a model that reads images |
| Use it for | Reading pages, searching, filling web forms | Desktop apps, showing you something on screen |

## The browser

### Turn it on

It is on unless you left it out during the install. To add it later:

```bash
kit add browser
coworker gateway restart --detach
```

Playwright MCP is installed from a lock file with integrity hashes. It drives a browser that is already on the machine; to choose which, pass `--browser /path/to/chrome`.

### Use it

Ask in plain words:

- `Open example.com and tell me the heading`
- `Search for the latest Tandem.cpp release and give me the link`
- `Fill in the form at http://localhost:3000/signup with test data and submit it`

The page reaches the model as text (an accessibility snapshot), not as a picture, so this works with any model and costs far less than reading screenshots. The browser runs hidden and does not take over your screen.

## Desktop control

!!! warning "Powerful by design"
    While desktop control is on, a model that reads your screen acts on your desktop with your user's access. It is off unless you choose it. Read [Staying in control](#staying-in-control) before you use it.

### Turn it on

```bash
kit add desktop
coworker gateway restart --detach
```

DeskDive is built from source, so this needs Rust 1.89 or newer (`rustup`, then `rustup default stable`). `wmctrl` is fetched without root if it is missing. `kit add desktop` stops when there is no graphical session. In a native Wayland session DeskDive can watch the screen but cannot click or type. The installer also leaves desktop control out when no chosen model reads images: it needs a model with an image projector, such as the catalogue's Qwen4 35B-A3B or Qwen3.8 27B.

### Use it

- `Open Files and go to Downloads`
- `Open the calculator and work out 17 × 23`
- `Show me the settings page for displays`

### Staying in control

While the agent controls the desktop, a bar appears at the top of the screen.

| You do | It does |
|---|---|
| Type in the bar | Steers the task underway, like a message in the chat |
| Move the mouse or press a key | Pauses the agent and gives you control back |
| Press **Stop**, or **Escape** twice | Ends the task and removes the bar |
| — | Destructive actions wait for you to click **Confirm**, which the model cannot do |

The bar is shown only while the desktop is in use.

### Making it faster

Almost all of the time in a desktop task is the model thinking, not the tools. On the test host a small form task took 109 seconds at Qwen4's default reasoning level and 16 seconds at `low`. The installer sets `low` for that model; `kit default <id> --effort low` or `/effort low` does it for others. See the [measurements](../desktop-and-browser.md#what-makes-it-fast-enough-to-use).


## Turning them off

```bash
kit remove browser
kit remove desktop
coworker gateway restart --detach
```

This takes them out of the agent's configuration. Their files stay under `tools/` in the install folder, so adding them again does not rebuild anything.

## If something is wrong

- The tools do not appear in the chat: restart the background process (`coworker gateway restart --detach`).
- Desktop control does nothing, or the bar stays on screen: see [Troubleshooting](../troubleshooting.md#desktop-control-does-nothing-or-the-bar-stays-on-screen).
- `kit doctor` checks every piece.
