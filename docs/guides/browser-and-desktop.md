# Browser and desktop control

The agent has two ways to act outside the terminal. The **browser tool** (`/playwright`) reads and works with web pages in a browser of its own. **Desktop control** (`/deskdive`) moves the mouse, types and reads the screen of your real desktop. This page is about turning them on and using them; [How browser and desktop work together](../desktop-and-browser.md) explains the design and the measurements behind it.

| | Browser | Desktop control |
|---|---|---|
| Command | `/playwright WHAT TO DO` | `/deskdive WHAT TO DO` |
| Program | Playwright MCP 0.0.87, by Microsoft | DeskDive, by lymvista, with four patches |
| On by default | Yes | Yes, when there is a screen and a model that reads images |
| Needs | A browser on the machine and a model that calls tools | A graphical session (X11 tested) and a model that reads images |
| Use it for | Reading pages, searching, filling web forms | Desktop apps, your own browser with your logins, showing you something on screen |

You do not have to choose. Ask in plain words and the agent picks: something from the web goes to the browser, something on your screen or in one of your apps goes to DeskDive.

## The browser

### Turn it on

It is on unless you left it out during the install. To add it later:

```bash
local-coworker add browser
local-coworker gateway restart --detach
```

Playwright MCP is installed from a lock file with integrity hashes. It drives a browser that is already on the machine; to choose which, pass `--browser /path/to/chrome`.

### Use it

Ask in plain words, or start with `/playwright` to be sure this tool is used:

- `/playwright search for the latest Tandem.cpp release and give me the link`
- `Open example.com and tell me the heading`
- `Fill in the form at http://localhost:3000/signup with test data and submit it`

The page reaches the model as text (an accessibility snapshot), not as a picture, so this works with any model that can call tools, and costs far less than reading screenshots.

The browser opens in a window you can watch, when there is a screen. Search sites and shops turn hidden browsers away far more often. On a machine without a screen it runs hidden by itself. To choose:

```bash
echo hidden > ~/coworker/tools/playwright-mcp/mode      # or: visible
local-coworker gateway restart --detach
```

It starts with an empty profile each time, so it is not logged in anywhere. Hermes's own browser tool is switched off while Playwright is installed, because a model that sees three ways to open a page often picks the wrong one.

## Desktop control

!!! warning "Powerful by design"
    While desktop control is on, a model that reads your screen acts on your desktop with your user's access. It acts only on a request of yours, and a bar shows when it does. Read [Staying in control](#staying-in-control) before you use it, or [leave it out](#turning-them-off).

### Set up with the rest

The installer builds DeskDive 0.2.0 from source with Local Coworker's four patches, and connects it to the chat. When Rust is not on the machine it is fetched for the build (about 120 MB) and removed afterwards, and `wmctrl` is fetched without root. You do nothing by hand.

It is left out, with the reason, when there is no graphical session, or when no chosen model reads images: it needs a model with an image projector, such as the catalogue's Qwen4 35B-A3B or Qwen3.8 27B. To add it later:

```bash
local-coworker add desktop
local-coworker gateway restart --detach
```

In a native Wayland session DeskDive can watch the screen but cannot click or type. Choose the Xorg session on the login screen.

### Check it

`local-coworker doctor` has a row for each part, and says what to do when one fails:

| Row | What it checks |
|---|---|
| DeskDive installed | The program starts, has all four patches, and its plugin and skill are on |
| DeskDive finds the display | There is a graphical session to work in |
| DeskDive can work the screen | It can take a picture of the screen and send mouse and keyboard input. Nothing is clicked in the check |
| wmctrl for window focus | It can bring a window to the front |
| deskdive tools answer | The chat gets its tools |

`local-coworker update` builds DeskDive again when its version or a patch changed.

### Use it

- `/deskdive open Files and go to Downloads`
- `Open the calculator and work out 17 × 23`
- `/computer-use open the calculator`: "computer use" is another name for DeskDive here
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

Almost all of the time in a desktop task is the model thinking, not the tools. On the test host a small form task took 109 seconds at Qwen4's default reasoning level and 16 seconds at `low`. The installer sets `low` for that model; `local-coworker default <id> --effort low` or `/effort low` does it for others. See the [measurements](../desktop-and-browser.md#what-makes-it-fast-enough-to-use).


## Turning them off

```bash
local-coworker remove browser
local-coworker remove desktop
local-coworker gateway restart --detach
```

This takes them out of the agent's configuration, and updates leave them out. Their files stay under `tools/` in the install folder, so adding them again does not rebuild anything.

## If something is wrong

- `/playwright` or `/deskdive` is missing from the `/` list: the selected model cannot call tools, or, for `/deskdive`, cannot read images. Switch with `/model`.
- The tools do not appear in the chat: restart the background process (`local-coworker gateway restart --detach`).
- Desktop control does nothing, or the bar stays on screen: see [Troubleshooting](../troubleshooting.md#desktop-control-does-nothing-or-the-bar-stays-on-screen).
- `local-coworker doctor` checks every piece.
