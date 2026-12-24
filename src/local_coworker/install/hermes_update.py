"""Moving an install to the Hermes version and patches this release pins, with a way back.

Hermes never updates itself here: its updater refuses (``LOCK``), and a new Hermes version arrives only
with a Local Coworker release, which was tested with it. The order is always the same: back up, move,
check, and put everything back when a step or a check fails.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import tempfile
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path

from .. import __version__
from ..handlers.errors import CoworkerError
from ..utils.system import download, output, say, sha256_file, step, warn
from .context import STATE, Context
from .migrate import OLD_STATE

# Hermes reads how it was installed from this file; for this value its updater names `local-coworker update` and stops.
LOCK = ".install_method"
LOCKED = "local-coworker"
# What an update may write, besides Hermes's own files. Models, notes, memories and sessions are never written.
SAVED = ("config.yaml", "skill-register.json", "SOUL.md", ".env", STATE, OLD_STATE, "relay-plugins.toml", "bin", "skins", "skills", "plugins", "checks",
         "runtimes/llamacpp/launch-profiles.json", "runtimes/llamacpp/presets.ini", "runtimes/llamacpp/swarm-table.json")
# Skills that Local Coworker itself takes out, because others took over their work.
REPLACED_SKILLS = {"desktop-control"}
DEAD = "Hermes did not start"
CANNOT_START = (DEAD, "version:", "settings:")          # how such a line of examine() begins
ENDS = (signal.SIGINT, signal.SIGHUP, signal.SIGTERM)   # Ctrl-C, a terminal window that is closed, and being told to stop
CHATS = ("state.db", "kanban.db", "projects.db")
KEPT_BACKUPS = 3


# ------------------------------------------------------------------ what is there, what is wanted
def fingerprint(ctx: Context) -> dict:
    """The pinned commit and a checksum of each patch: the Hermes this release wants."""
    pin = ctx.pins["hermes-agent"]
    folder = ctx.project / "patches" / "hermes-agent"
    return {"commit": pin["commit"], "patches": {name: sha256_file(folder / name) for name in pin["patches"]}}


def git(ctx: Context, *args, check: bool = True) -> str:
    done = subprocess.run(["git", "-C", str(ctx.checkout), *args], capture_output=True, text=True, check=False)
    if check and done.returncode:
        raise CoworkerError(f"git {args[0]} failed in {ctx.checkout}: {(done.stderr or done.stdout).strip()[-600:]}")
    return done.stdout


def changed_files(ctx: Context) -> dict[str, str]:
    """Every file of the checkout that differs from its commit -> 'changed', 'new' or 'gone'. Ignored files are not listed."""
    found = {}
    for entry in git(ctx, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all").split("\0"):
        if len(entry) > 3:
            code, name = entry[:2], entry[3:]
            found[name] = "new" if code == "??" or "A" in code else "gone" if "D" in code else "changed"
    return found


def patched(ctx: Context) -> bool:
    """Whether the checkout is the pinned commit with exactly this release's patches in it."""
    wanted = fingerprint(ctx)
    if output(["git", "-C", str(ctx.checkout), "rev-parse", "HEAD"]) != wanted["commit"]:
        return False
    if not wanted["patches"]:
        return True
    last = ctx.project / "patches" / "hermes-agent" / list(wanted["patches"])[-1]
    return subprocess.run(["git", "apply", "--check", "--reverse", str(last)], cwd=ctx.checkout,
                          capture_output=True, check=False).returncode == 0


@contextmanager
def as_released(ctx: Context, *parts: str):
    """These folders of Hermes as this release has them, in a temporary folder: from the pinned commit and the patches,
    not from the files in the checkout, which any program may have changed since."""
    wanted = fingerprint(ctx)
    (ctx.root / "cache").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ctx.root / "cache") as folder:
        out = Path(folder) / "hermes"
        out.mkdir()

        def run(*args, **more) -> bytes:
            done = subprocess.run(["git", *map(str, args)], cwd=ctx.checkout, env={**os.environ, "GIT_INDEX_FILE": f"{folder}/index"},
                                  capture_output=True, check=False, **more)
            if done.returncode:
                raise CoworkerError(f"Hermes's own files could not be read from {ctx.checkout}: "
                                    + done.stderr.decode(errors="replace").strip()[-400:])
            return done.stdout
        run("read-tree", wanted["commit"])
        for name in wanted["patches"]:
            run("apply", "--cached", ctx.project / "patches" / "hermes-agent" / name)
        run("checkout-index", "-z", "--stdin", f"--prefix={out}/", input=run("ls-files", "-z", "--", *parts))
        yield out


def new_files(patch: Path) -> list[str]:
    """The files ``patch`` creates."""
    return re.findall(r"^--- /dev/null\n\+\+\+ b/(.+?)\t?$", patch.read_text(encoding="utf-8", errors="replace"), re.MULTILINE)


def lock(ctx: Context) -> None:
    """Tell Hermes that it does not update itself here."""
    ctx.runner.write(ctx.checkout / LOCK, LOCKED + "\n")


# ------------------------------------------------------------------ backup
def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def copy_database(source: Path, target: Path) -> None:
    """A consistent copy, also while the chat is writing to it."""
    with closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)) as old, \
            closing(sqlite3.connect(target)) as new:
        old.backup(new)
    target.chmod(0o600)


def back_up(ctx: Context, reason: str = "update") -> Path:
    """Copy what the update may change into ``backups/``. Returns that folder."""
    folder = ctx.root / "backups" / f"{reason}-{time.strftime('%Y%m%d-%H%M%S')}"
    while folder.exists():
        time.sleep(0.2)          # two within one second: the name is also the order they were made in
        folder = folder.with_name(f"{reason}-{time.strftime('%Y%m%d-%H%M%S')}")
    if ctx.runner.dry_run:
        say(f"  would back up settings, skills, chats and Hermes's changed files to {folder}")
        return folder
    folder.mkdir(parents=True, mode=0o700)
    links = {}
    for name in SAVED:
        source, target = ctx.root / name, folder / "home" / name
        if source.is_symlink():
            links[name] = os.readlink(source)        # what it leads to is saved as well: an update writes there
        if source.is_dir():
            shutil.copytree(source, target, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"),
                            ignore_dangling_symlinks=True)
        elif source.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    for name in CHATS:
        if (ctx.root / name).is_file():
            copy_database(ctx.root / name, folder / name)
    files = changed_files(ctx)
    for name, kind in files.items():
        if kind != "gone":
            target = folder / "hermes-agent" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ctx.checkout / name, target, follow_symlinks=False)
    facts = {path.parent.name: path.read_text(encoding="utf-8") for path in (ctx.root / "installs").glob("*/facts.json")}
    note = {"made": time.strftime("%Y-%m-%d %H:%M:%S"), "by": __version__, "commit": git(ctx, "rev-parse", "HEAD").strip(),
            "files": files, "links": links, "facts": facts, "lock": (ctx.checkout / LOCK).is_file(),
            "chats": {name: _digest(folder / name) for name in CHATS if (folder / name).is_file()}}
    # Written last: a backup without it was interrupted and is never restored from.
    (folder / "backup.json").write_text(json.dumps(note, indent=2) + "\n", encoding="utf-8")
    say(f"  backup: {folder}")
    return folder


def backups(ctx: Context) -> list[Path]:
    """Complete backups made by an update, newest first."""
    found = [path.parent for path in (ctx.root / "backups").glob("*-*/backup.json")
             if re.fullmatch(r"(update|rollback)-\d{8}-\d{6}", path.parent.name)]
    return sorted(found, key=lambda path: path.name.split("-", 1)[1], reverse=True)


def prune(ctx: Context, keep: int = KEPT_BACKUPS) -> None:
    """Only folders this module made, and only when newer ones exist."""
    for folder in backups(ctx)[keep:]:
        shutil.rmtree(folder)
        say(f"  removed the old backup {folder.name}")


# ------------------------------------------------------------------ moving Hermes
def move(ctx: Context) -> bool:
    """Put the checkout on the pinned commit with this release's patches. True when the commit changed."""
    from .steps.common import apply_patches
    pin = ctx.pins["hermes-agent"]
    if ctx.runner.dry_run:
        ctx.runner.run(["git", "fetch", "--filter=blob:none", "origin", pin["commit"]], cwd=ctx.checkout)
        ctx.runner.run(["git", "checkout", "--force", "--detach", pin["commit"]], cwd=ctx.checkout)
        apply_patches(ctx, ctx.checkout, ctx.project / "patches" / "hermes-agent", pin["patches"])
        return False
    before = git(ctx, "rev-parse", "HEAD").strip()
    if subprocess.run(["git", "-C", str(ctx.checkout), "cat-file", "-e", pin["commit"] + "^{commit}"],
                      capture_output=True, check=False).returncode:
        ctx.runner.run(["git", "fetch", "--filter=blob:none", "origin", pin["commit"]], cwd=ctx.checkout, capture=True)
    # Files the old and the new patches create are not Hermes's, so the checkout below leaves them and
    # the patch would then refuse to create them. All of them are in the backup.
    ours = set((ctx.state().get("components", {}).get("hermes") or {}).get("created") or [])
    for name in pin["patches"]:
        ours.update(new_files(ctx.project / "patches" / "hermes-agent" / name))
    for name, kind in changed_files(ctx).items():
        if kind == "new" and name in ours:
            (ctx.checkout / name).unlink()
    git(ctx, "checkout", "--quiet", "--force", "--detach", pin["commit"])
    apply_patches(ctx, ctx.checkout, ctx.project / "patches" / "hermes-agent", pin["patches"])
    lock(ctx)
    return before != pin["commit"]


def put_in_place(ctx: Context, always: bool = False) -> None:
    """The pinned Hermes with this release's patches, its packages when the version changed, and the lock."""
    if always or ctx.runner.dry_run or not patched(ctx):
        step("Hermes Agent")
        if move(ctx):
            finish(ctx, ctx.pins["hermes-agent"])
    else:
        say(f"  Hermes {ctx.pins['hermes-agent']['version']} and its patches are in place")
    lock(ctx)
    if not ctx.runner.dry_run:
        record(ctx)


def record(ctx: Context) -> None:
    """Remember what was put in place, so the next update knows which files are ours."""
    pin = ctx.pins["hermes-agent"]
    created = sorted({name for patch in pin["patches"] for name in new_files(ctx.project / "patches" / "hermes-agent" / patch)})
    ctx.mark("hermes", commit=pin["commit"], version=pin["version"], patches=fingerprint(ctx)["patches"], created=created,
             by=__version__)


def program_version(folder: Path) -> str | None:
    """The Local Coworker version that had set up what ``folder`` holds."""
    try:
        state = json.loads((folder / "home" / STATE).read_text(encoding="utf-8"))
        return state["components"]["hermes"].get("by")
    except (OSError, ValueError, KeyError):
        return None


def finish(ctx: Context, pin: dict) -> None:
    """Dependencies, commands and builds of another Hermes version, by that version's own installer."""
    cache = ctx.root / "cache" / "local-coworker"
    installer = cache / f"hermes-install-{pin['commit'][:12]}.sh"
    if not installer.is_file() or sha256_file(installer) != pin["installer_sha256"]:
        cache.mkdir(parents=True, exist_ok=True)
        download(pin["installer_url"], installer, sha256=pin["installer_sha256"])
    for stage in ("python-deps", "products"):
        ctx.runner.run(["bash", installer, "--stage", stage, "--commit", pin["commit"], "--dir", ctx.checkout,
                        "--hermes-home", ctx.root, "--non-interactive", "--skip-computer-use"], env=ctx.env())


# ------------------------------------------------------------------ checks
def examine(ctx: Context) -> dict:
    """What Hermes itself finds in this install: its version, commands, skills, plugins, chats and models."""
    script = ctx.project / "agent" / "checks" / "hermes-check.py"
    done = subprocess.run([str(ctx.hermes_python()), "-I", str(script), str(ctx.checkout)], capture_output=True, text=True,
                          timeout=180, env={**os.environ, **ctx.env(), "PYTHONDONTWRITEBYTECODE": "1"}, check=False)
    line = (done.stdout.strip().splitlines() or [""])[-1]
    try:
        return json.loads(line)
    except ValueError:
        return {"errors": [f"{DEAD}: " + (done.stderr or done.stdout).strip()[-600:]]}


def _known(error: str, before: list[str]) -> bool:
    """Whether this was wrong already. A plugin that fails may word it differently each time."""
    return error in before or (error.startswith("plugin ") and error.split(":")[0] in {old.split(":")[0] for old in before})


def lost(before: dict, after: dict, removed=()) -> list[str]:
    """What an update broke or lost: every line is a reason to go back. ``removed`` are the settings
    (dotted) that the update took out on purpose. What was broken before is not the update's doing."""
    old, now = list(before.get("errors") or []), set(after.get("settings") or [])
    problems = [error for error in after.get("errors") or [] if error.startswith(DEAD) or not _known(error, old)]
    for what in ("skills", "plugins", "models", "settings"):
        gone = sorted(set(before.get(what) or []) - set(after.get(what) or []))
        if what == "skills":
            gone = [name for name in gone if name not in REPLACED_SKILLS]
        if what == "settings":
            # One value may have become a group of them; that is a change, not a loss.
            gone = [name for name in gone if not any(name == key or name.startswith(key + ".") for key in removed)
                    and not any(key.startswith(name + ".") for key in now)]
        if gone:
            problems.append(f"{what} missing afterwards: " + ", ".join(gone[:12]) + (" ..." if len(gone) > 12 else ""))
    if (after.get("chats") or 0) < (before.get("chats") or 0):
        problems.append(f"chats: {before['chats']} before, {after.get('chats')} after")
    return problems


# ------------------------------------------------------------------ going back
def _put_back(source: Path, target: Path) -> None:
    """Copy a file, a link or a folder of them over ``target``. Each file changes in one step, so a
    running program never sees half of one."""
    if source.is_dir() and not source.is_symlink():
        for path in sorted(source.rglob("*")):
            if path.is_symlink() or not path.is_dir():
                _put_back(path, target / path.relative_to(source))
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    fresh = target.with_name(target.name + ".restoring")
    fresh.unlink(missing_ok=True)
    shutil.copy2(source, fresh, follow_symlinks=False)
    os.replace(fresh, target)


def saved_files(ctx: Context) -> set[str]:
    """Every file and link an update may write, relative to the install."""
    found = set()
    for name in SAVED:
        path = ctx.root / name
        inside = path.rglob("*") if path.is_dir() else [path]
        found.update(str(item.relative_to(ctx.root)) for item in inside
                     if "__pycache__" not in item.parts and (item.is_symlink() or item.is_file()))
    return found


def _remove(ctx: Context, names) -> None:
    """Take away files an update added, and the folders that are empty without them."""
    for name in names:
        path = ctx.root / name
        path.unlink(missing_ok=True)
        for parent in path.parents:
            if parent == ctx.root or not parent.is_dir() or any(parent.iterdir()):
                break
            parent.rmdir()


def _schema(path: Path) -> list:
    try:
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)) as db:
            return db.execute("SELECT * FROM schema_version").fetchall()
    except sqlite3.Error:
        return []


def restore(ctx: Context, folder: Path) -> list[str]:
    """Put Hermes and the settings back as ``folder`` has them. Chats are only replaced when a newer Hermes
    changed how they are stored, because the older one could not read them. Returns what the user should know."""
    note = json.loads((folder / "backup.json").read_text(encoding="utf-8"))
    said = []
    from .steps.common import skill_register
    register = skill_register(ctx)          # Hermes's own module, before an older Hermes without it is back
    in_use = register.read(ctx.root)["saved"] if register else {}
    for name, kind in changed_files(ctx).items():
        if kind == "new" and name not in note["files"]:
            (ctx.checkout / name).unlink()
    git(ctx, "checkout", "--quiet", "--force", "--detach", note["commit"])
    for name, kind in note["files"].items():
        if kind == "gone":
            (ctx.checkout / name).unlink(missing_ok=True)
        else:
            _put_back(folder / "hermes-agent" / name, ctx.checkout / name)
    if not note.get("lock"):
        (ctx.checkout / LOCK).unlink(missing_ok=True)
    _remove(ctx, note.get("added") or [])
    links = note.get("links") or {}
    for name in SAVED:
        saved, target = folder / "home" / name, ctx.root / name
        if name in links and not target.is_symlink():
            if target.is_dir():
                shutil.rmtree(target)
            target.unlink(missing_ok=True)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.symlink_to(links[name])
        if saved.exists() or saved.is_symlink():
            _put_back(saved, target.resolve() if name in links else target)
    if register:
        # What the user saved after the backup stays, and stays in use. What went back is in use as it was then.
        register.save(ctx.root, [ctx.root / place for place, form in in_use.items()
                                 if (ctx.root / place).exists() and register.form(ctx.root / place) == form])
    for name, text in (note.get("facts") or {}).items():
        path = ctx.root / "installs" / name / "facts.json"
        if path.is_file() and path.read_text(encoding="utf-8") != text:
            ctx.runner.write(path, text, mode=0o600)
    for name in note.get("chats") or {}:
        if _schema(ctx.root / name) != _schema(folder / name):
            newer = f"{name}.newer-hermes"
            if (ctx.root / newer).exists():
                newer += time.strftime("-%Y%m%d-%H%M%S")
            # The newest chats may still be in the file ending in -wal, so the three stay together.
            for part in ("", "-wal", "-shm"):
                if (ctx.root / (name + part)).exists():
                    os.replace(ctx.root / (name + part), ctx.root / (newer + part))
            _put_back(folder / name, ctx.root / name)
            said.append(f"{name} is back as it was at {note['made']}; the newer one is kept as {newer}")
    return said


@contextmanager
def uninterrupted():
    """Ctrl-C waits, and so do the other signals in ``ENDS``: neither this process nor the ones it starts are stopped
    half way. One that comes meanwhile is dropped."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    before = {number: signal.getsignal(number) for number in ENDS}
    signal.pthread_sigmask(signal.SIG_BLOCK, ENDS)
    try:
        yield
    finally:
        for number in ENDS:
            signal.signal(number, signal.SIG_IGN)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, ENDS)
        for number, handler in before.items():
            signal.signal(number, handler)


@contextmanager
def like_ctrl_c():
    """A closed terminal window and a request to stop take the same way out as Ctrl-C: back to how it was."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def stop(number, _frame):
        if number == signal.SIGHUP:          # nobody reads the output any more, and writing to it would fail
            nowhere = os.open(os.devnull, os.O_WRONLY)
            for stream in (1, 2):
                os.dup2(nowhere, stream)
        raise KeyboardInterrupt
    before = {number: signal.signal(number, stop) for number in (signal.SIGHUP, signal.SIGTERM)}
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def updated(ctx: Context, change) -> Path | None:
    """Run ``change()`` with a backup before it and a check after it, and undo it when either goes wrong.

    ``change`` puts Hermes and everything around it in place. Returns the backup.
    """
    with like_ctrl_c():
        return _updated(ctx, change)


def _updated(ctx: Context, change) -> Path | None:
    step("Backing up")
    before = {} if ctx.runner.dry_run else examine(ctx)
    folder = back_up(ctx)
    if ctx.runner.dry_run:
        change()
        return None
    there = saved_files(ctx)

    def note_added() -> None:
        # What is new belongs to the update; what the user adds later does not, and stays in a later rollback.
        page = folder / "backup.json"
        note = {**json.loads(page.read_text(encoding="utf-8")), "added": sorted(saved_files(ctx) - there)}
        ctx.runner.write(page, json.dumps(note, indent=2) + "\n")
    try:
        change()
        step("Checking the updated Hermes")
        problems = lost(before, examine(ctx), ctx.removed_settings)
        if problems:
            raise CoworkerError("the check after the update failed:\n  " + "\n  ".join(problems))
    except BaseException as error:  # also Ctrl-C: half an update is what this must never leave
        with uninterrupted():
            step("Going back to how it was")
            note_added()
            for line in restore(ctx, folder):
                warn(line)
            was_dead = any(line.startswith(DEAD) for line in before.get("errors") or [])
            again = [] if was_dead else lost(before, examine(ctx))
            if again and (note_pin := previous_pin(ctx, folder)):
                finish(ctx, note_pin)         # its Python packages were replaced: let that version install its own
                again = lost(before, examine(ctx))
        kept = f"The backup is kept at {folder}."
        if again:
            raise CoworkerError(f"{error}\n\nGoing back did not bring everything back:\n  " + "\n  ".join(again)
                                + f"\n{kept}") from error
        if isinstance(error, KeyboardInterrupt):
            raise
        raise CoworkerError(f"{error}\n\nNothing was changed: Hermes, settings, skills and chats are as before. {kept}") from error
    note_added()
    say("  Hermes starts; settings, models, skills, plugins and chats are all there")
    prune(ctx)
    return folder


def previous_pin(ctx: Context, folder: Path) -> dict | None:
    """The pin the backed-up Hermes came from, when its installer is still here to repair it with."""
    commit = json.loads((folder / "backup.json").read_text(encoding="utf-8"))["commit"]
    installer = ctx.root / "cache" / "local-coworker" / f"hermes-install-{commit[:12]}.sh"
    script = subprocess.run(["git", "-C", str(ctx.checkout), "show", f"{commit}:scripts/install.sh"], capture_output=True, check=False)
    if script.returncode:
        return None
    installer.parent.mkdir(parents=True, exist_ok=True)
    installer.write_bytes(script.stdout)
    return {"commit": commit, "installer_sha256": sha256_file(installer), "installer_url": ""}


def roll_back(ctx: Context, folder: Path | None = None) -> Path:
    """Undo the newest update on request. What is there now is backed up first."""
    found = backups(ctx)
    folder = folder or (found[0] if found else None)
    if folder is None or not (folder / "backup.json").is_file():
        raise CoworkerError(f"no backup of an update was found in {ctx.root / 'backups'}")
    step(f"Going back to {folder.name}")
    if ctx.runner.dry_run:
        say(f"  would restore Hermes, settings, skills and plugins from {folder}")
        return folder
    known = list(examine(ctx).get("errors") or [])
    back_up(ctx, "rollback")
    commit = git(ctx, "rev-parse", "HEAD").strip()
    for line in restore(ctx, folder):
        warn(line)
    result = examine(ctx)
    if any(not _known(line, known) for line in result.get("errors") or []) and git(ctx, "rev-parse", "HEAD").strip() != commit and (pin := previous_pin(ctx, folder)):
        finish(ctx, pin)
        result = examine(ctx)
    wrong = [line for line in result.get("errors") or [] if line.startswith(CANNOT_START) or not _known(line, known)]
    if any(line.startswith(CANNOT_START) for line in wrong):
        raise CoworkerError("Hermes does not start after going back:\n  " + "\n  ".join(wrong))
    for line in wrong:
        warn(f"after going back: {line}")
    say("  done. Restart: local-coworker gateway restart --detach")
    return folder
