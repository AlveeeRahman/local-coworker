"""Setup steps: the browser (Playwright) and the desktop (DeskDive)."""

from __future__ import annotations

import os
import platform
import shutil
import tarfile
import tempfile
from pathlib import Path

from ...handlers import doctor
from ...handlers.errors import CoworkerError
from ...utils.system import download, human, say, step, warn, which
from ..context import Context
from .agent_files import copy_skill, write_launch_skills
from .common import patched_checkout, plugins_there, to_switch_on
from .skills import write_skill_map


def mcp_server_answers(ctx: Context, call: tuple[str, str], server: list[str]) -> bool:
    checker = ctx.project / "agent" / "checks" / "mcp-call.py"
    try:
        done = ctx.runner.run(["python3", "-I", checker, "--call", call[0], call[1], "--", *server],
                              check=False, capture=True, quiet=True, timeout=120)
    except CoworkerError:
        return False   # no answer in time counts as a browser that does not work here
    return done is not None and done.returncode == 0 and "isError\": true" not in (done.stdout or "")


def set_up_browser(ctx: Context) -> None:
    step("Browser control (Playwright)")
    pin = ctx.pins["playwright-mcp"]
    node, npm = ctx.node_bin("node"), ctx.node_bin("npm")
    if not node or not npm:
        if ctx.runner.dry_run:
            node, npm = "node", "npm"
        else:
            raise CoworkerError("Node.js was not found. Hermes normally ships it under tools/; install Node 20+ and retry.")
    home = ctx.root / "tools" / "playwright-mcp"
    cli = home / "node_modules" / "@playwright" / "mcp" / "cli.js"
    if not cli.exists():
        # `npm ci` installs exactly what the lock file lists and checks each package's integrity
        # hash. Install scripts are off: Local Coworker uses a browser already on the machine.
        lock = ctx.project / pin["lock"]
        for name in ("package.json", "package-lock.json"):
            ctx.runner.copy(lock / name, home / name)
        ctx.runner.run([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund", "--prefix", home],
                       env={"PATH": f"{Path(node).parent}:{os.environ.get('PATH', '')}"})
    else:
        say("  Playwright MCP already installed")
    # Choose the browser by test. On Ubuntu 24.04 only a packaged browser can use its sandbox.
    chosen = ctx.options.get("browser_path")   # --browser PATH
    base = [node, str(cli), "--headless", "--isolated"]
    if not chosen and not ctx.runner.dry_run:
        for candidate in ctx.hw["browsers"]:
            if mcp_server_answers(ctx, ("browser_navigate", '{"url":"about:blank"}'),
                          [*base, "--executable-path", candidate]):
                chosen = candidate
                break
        if not chosen and mcp_server_answers(ctx, ("browser_navigate", '{"url":"about:blank"}'), base):
            chosen = ""  # Playwright's own browser works here
        elif not chosen:
            raise CoworkerError(
                "no browser passed the test with its sandbox on. Install Brave or Google Chrome from its "
                "package (their system profile allows the sandbox on Ubuntu 24.04) and run `local-coworker add browser`.")
    elif not chosen:
        chosen = (ctx.hw["browsers"] or [""])[0]
    args = ["--executable-path", chosen] if chosen else []
    args += ["--output-dir", str(ctx.root / "workspace" / "playwright-mcp")]
    ctx.runner.copy(ctx.project / "agent" / "scripts" / "playwright-local", ctx.root / "bin" / "playwright-local", mode=0o755)
    ctx.runner.copy(ctx.project / "agent" / "scripts" / "session-display.sh", ctx.root / "bin" / "session-display.sh")
    known = _server_there(ctx, "playwright")
    ctx.merge_config({
        "set": {"mcp_servers": {"playwright": {
            "command": "/usr/bin/env",
            # Hermes starts tool servers with a reduced environment, and expands ${VAR} at connect time.
            "args": ["DISPLAY=${DISPLAY}", "XAUTHORITY=${XAUTHORITY}", f"PLAYWRIGHT_NODE={node}",
                     str(ctx.root / "bin" / "playwright-local"), *args],
            **({} if known else {"enabled": True}),
            # Runs arbitrary JavaScript with Playwright's own privileges.
            "tools": {"exclude": ["browser_run_code_unsafe"]}}}},
        # Hermes's own browser tool would compete with it for every web request.
        "append": {} if known else {"agent.disabled_toolsets": ["browser"]}})
    mode = home / "mode"
    if ctx.options.get("browser_hidden") is not None:
        ctx.runner.write(mode, "hidden\n" if ctx.options["browser_hidden"] else "visible\n")
    say(f"  browser: {chosen or 'the one Playwright ships'}")
    connect_screen_skill(ctx, "web/playwright")
    ctx.mark("browser", browser=chosen or "bundled")


def _server_there(ctx: Context, name: str) -> bool:
    """In a refresh: whether the tool server is set up already. On or off is then the user's choice."""
    return bool(ctx.options.get("refresh")) and name in (doctor.read_config(ctx).get("mcp_servers") or {})


def browser_in_use(ctx: Context) -> str | None:
    """The browser an install already uses, so refreshing it does not pick another."""
    args = ((doctor.read_config(ctx).get("mcp_servers") or {}).get("playwright") or {}).get("args") or []
    if "--executable-path" in args[:-1]:
        return args[args.index("--executable-path") + 1]
    return None


def connect_screen_skill(ctx: Context, skill: str) -> None:
    """The skill that says how to use a tool server."""
    copy_skill(ctx, skill)
    write_launch_skills(ctx)
    # The one skill that covered both until 1.5 would compete with the two that replace it.
    old = ctx.root / "skills" / "productivity" / "desktop-control"
    if old.is_dir() and not old.is_symlink() and sorted(item.name for item in old.iterdir()) == ["SKILL.md"]:
        say(f"  removing {old} (replaced by the skills playwright and deskdive)")
        if not ctx.runner.dry_run:
            shutil.rmtree(old)
    write_skill_map(ctx)


def set_up_desktop(ctx: Context) -> None:
    step("Desktop control (DeskDive)")
    hw = ctx.hw
    if hw["display"] == "none":
        raise CoworkerError("no display found. Desktop control needs a graphical session.")
    if hw["display"] == "wayland":
        warn("this is a native Wayland session: DeskDive can watch the screen but cannot click or type. "
             "Log in with an X11 session to drive the desktop.")
    pin = ctx.pins["deskdive"]
    target = ctx.root / "tools" / "deskdive" / "deskdive"
    built = deskdive_build(ctx)
    given = ctx.options.get("deskdive_binary")
    if given:
        ctx.runner.copy(Path(given).expanduser(), target, mode=0o755)
    elif target.exists() and ((ctx.state().get("components") or {}).get("desktop") or {}).get("build") == built:
        say("  DeskDive already built")
    else:
        rust, rust_env = rust_for(ctx, pin)
        source = ctx.root / "engine" / "DeskDive"
        cached = ctx.options.get("deskdive_source")
        patched_checkout(ctx, pin["repo"], pin["commit"], source, ctx.project / "patches" / "deskdive", pin["patches"],
                         Path(cached) if cached else None)
        # The published binary needs a newer glibc than Ubuntu 24.04 has, so build it here.
        ctx.runner.run(["cargo", "build", "--release", "--locked"], cwd=source, env=rust_env)
        ctx.runner.copy(source / "target" / "release" / "deskdive", target, mode=0o755)
        for notice in ("LICENSE-MIT", "LICENSE-APACHE", "NOTICE", "THIRD_PARTY_LICENSES"):
            if ctx.runner.dry_run or (source / notice).exists():
                ctx.runner.copy(source / notice, target.parent / notice)
        if not ctx.runner.dry_run:
            # Only the program is needed from here on; the build leaves 700 MB, and Rust itself 600 MB.
            for used in filter(None, (source / "target", rust)):
                shutil.rmtree(used, ignore_errors=True)
    if not which("wmctrl") and not (ctx.root / "tools" / "wmctrl" / "wmctrl").exists():
        # DeskDive brings a window to the front with wmctrl and its own doctor does not check for it.
        say("  wmctrl is missing: fetching the package without root")
        with tempfile.TemporaryDirectory() as tmp:
            done = ctx.runner.run(["apt", "download", "wmctrl"], cwd=tmp, check=False, capture=True)
            debs = [] if ctx.runner.dry_run else list(Path(tmp).glob("wmctrl_*.deb"))
            if ctx.runner.dry_run:
                ctx.runner.run(["dpkg", "-x", "wmctrl_*.deb", f"{tmp}/x"])
            elif done.returncode == 0 and debs:
                ctx.runner.run(["dpkg", "-x", debs[0], Path(tmp) / "x"])
                ctx.runner.copy(Path(tmp) / "x" / "usr" / "bin" / "wmctrl", ctx.root / "tools" / "wmctrl" / "wmctrl",
                                mode=0o755)
            else:
                warn("could not fetch wmctrl. Install it with: sudo apt install wmctrl  "
                     "(without it the agent cannot bring a window to the front)")
    connect_desktop(ctx)
    ctx.mark("desktop", commit=pin["commit"], build=None if given else built)
    state = ctx.state()
    if "desktop" in state.get("left_out", []):
        state["left_out"].remove("desktop")
        ctx.save_state(state)


def rust_for(ctx: Context, pin: dict) -> tuple[Path | None, dict]:
    """Rust to build DeskDive with: the machine's own when it is new enough. Otherwise the pinned one,
    fetched into the install for this build only. Returns its folder, to remove afterwards, and the environment."""
    def number(text: str) -> tuple:
        return tuple(int(part) for part in text.split(".")[:2])

    cargo, rust = ctx.hw["tools"].get("cargo"), pin["rust"]
    if cargo and number(cargo) >= number(pin["min_cargo"]):
        return None, {}
    files = rust["files"].get(platform.machine())
    if not files:
        raise CoworkerError(f"building DeskDive needs Rust {pin['min_cargo']} or newer, and none is pinned for "
                            f"{platform.machine()}. Install it from https://rustup.rs and run `local-coworker add desktop`.")
    home = ctx.root / "engine" / f"rust-{rust['version']}"
    env = {"PATH": f"{home / 'bin'}:{os.environ.get('PATH', '')}", "CARGO_HOME": str(home / "cargo-home")}
    say(f"  {'Rust ' + cargo + ' is too old' if cargo else 'Rust is not installed'}: fetching Rust {rust['version']} for this "
        f"build ({human(sum(item['bytes'] for item in files))}); it is removed afterwards")
    for item in files:
        archive = home / "download" / item["name"]
        if ctx.runner.dry_run:
            ctx.runner.run(["curl", "-L", "-o", archive, rust["url"] + item["name"]])
            continue
        download(rust["url"] + item["name"], archive, size=item["bytes"], sha256=item["sha256"])
        with tarfile.open(archive, "r:xz") as bundle:      # its checksum is pinned above
            bundle.extractall(home / "download", **({"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}))
        unpacked = archive.with_name(item["name"][:-len(".tar.xz")])
        ctx.runner.run(["bash", unpacked / "install.sh", f"--prefix={home}", "--disable-ldconfig"], capture=True, quiet=True)
        shutil.rmtree(unpacked)
    return home, env


def deskdive_build(ctx: Context) -> dict:
    """What a DeskDive built by Local Coworker is made of; an install remembers it."""
    pin = ctx.pins["deskdive"]
    return {"commit": pin["commit"], "patches": pin["patches"]}


def connect_desktop(ctx: Context) -> None:
    """The settings, plugin and skill that make DeskDive part of the chat."""
    known = _server_there(ctx, "deskdive")
    # One way to control the screen: Hermes's own tool for it is off, and its skill `computer-use` hands over to
    # DeskDive. An install from before learns this once; whoever turns the tool on again keeps it.
    state = ctx.state()
    chosen = state.setdefault("chosen_once", [])
    rival = [] if known and "computer_use" in chosen else ["computer_use"]
    # Hermes starts MCP servers with a reduced environment, and expands ${VAR} at connect time.
    ctx.merge_config({"set": {"mcp_servers": {"deskdive": {
        "command": "/usr/bin/env",
        "args": ["DISPLAY=${DISPLAY}", "XAUTHORITY=${XAUTHORITY}", str(ctx.root / "bin" / "deskdive-local"), "mcp"],
        **({} if known else {"enabled": True})}}},
        "append": {"agent.disabled_toolsets": rival} if rival else {}})
    if "computer_use" not in chosen:
        chosen.append("computer_use")
        ctx.save_state(state)
    on = to_switch_on(ctx, ["desktop-control"], plugins_there(ctx))
    ctx.runner.copy(ctx.project / "agent" / "scripts" / "session-display.sh", ctx.root / "bin" / "session-display.sh")
    ctx.runner.copy(ctx.project / "agent" / "plugins" / "desktop-control", ctx.root / "plugins" / "desktop-control")
    ctx.merge_config({"set": {"plugins": {"entries": {"desktop-control": {"allow_gateway_injection": True}}}},
                      "append": {"plugins.enabled": on}})
    connect_screen_skill(ctx, "productivity/deskdive")
