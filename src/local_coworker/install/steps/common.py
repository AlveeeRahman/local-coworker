"""What several setup steps share: pinned checkouts, patches, checked downloads, locked environments."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from ...handlers.errors import CoworkerError
from ...llm import huggingface
from ...utils.system import download, human, output, safe_text, say, sha256_file, warn
from ..context import Context

SKILL_LIMITS = {"files": 400, "bytes": 8 << 20}


def run_git(ctx: Context, *args, cwd=None, check=True, capture=False):
    return ctx.runner.run(["git", *args], cwd=cwd, check=check, capture=capture, quiet=capture)


def current_commit(path: Path) -> str:
    return output(["git", "-C", str(path), "rev-parse", "HEAD"])


def checkout_at(ctx: Context, repo: str, commit: str, target: Path, cached: Path | None = None) -> None:
    """A checkout of ``repo`` at ``commit`` in ``target``. ``cached`` reuses a prepared tree."""
    if target.joinpath(".git").exists() and current_commit(target) == commit:
        say(f"  {target.name}: already at {commit[:10]}")
        return
    if cached is not None:
        if not cached.is_dir():
            raise CoworkerError(f"{cached} is not a directory")
        say(f"  {target.name}: copying the prepared tree at {cached}")
        ctx.runner.copy(cached, target)
        return
    if target.exists() and any(target.iterdir()) and not target.joinpath(".git").exists():
        raise CoworkerError(f"{target} exists and is not a git checkout. Move it away and run again.")
    if not target.joinpath(".git").exists():
        run_git(ctx, "clone", "--filter=blob:none", "--no-checkout", repo, target)
    else:
        run_git(ctx, "fetch", "--filter=blob:none", "origin", commit, cwd=target, check=False)
    run_git(ctx, "checkout", "--detach", commit, cwd=target)


def apply_patches(ctx: Context, target: Path, folder: Path, names: list[str]) -> None:
    """Apply each patch once, in order. A patch that is already in the tree is skipped.

    The patches stack: a later one may change lines an earlier one wrote, and then the earlier
    one no longer reverses by itself. So the newest patch that reverses cleanly marks how far
    this tree is, and everything before it is in place too.
    """
    done = 0
    # A folder that is no repository of its own, inside one of the user's: git would skip every file and call it done.
    here = {"GIT_CEILING_DIRECTORIES": str(target.resolve().parent)}
    for name in names:
        if not (folder / name).exists():
            raise CoworkerError(f"missing patch {folder / name}")
    if not ctx.runner.dry_run:
        for index in range(len(names), 0, -1):
            reverse = ctx.runner.run(["git", "apply", "--check", "--reverse", folder / names[index - 1]], cwd=target,
                                     env=here, check=False, capture=True, quiet=True)
            if reverse.returncode == 0:
                done = index
                break
    for name in names[:done]:
        say(f"  patch already applied: {name}")
    for name in names[done:]:
        patch = folder / name
        if ctx.runner.dry_run:
            ctx.runner.run(["git", "apply", patch], cwd=target, env=here)
            continue
        forward = ctx.runner.run(["git", "apply", "--check", patch], cwd=target, env=here, check=False, capture=True, quiet=True)
        if forward.returncode != 0:
            raise CoworkerError(f"{name} does not apply to {target} (is it on the pinned commit?):\n"
                           f"{(forward.stdout or '').strip()[-800:]}")
        ctx.runner.run(["git", "apply", patch], cwd=target, env=here)
        say(f"  patch applied: {name}")


PATCHED = "local-coworker-patches.json"         # inside .git: the patches a source tree was given


def patched_checkout(ctx: Context, repo: str, commit: str, target: Path, folder: Path, names: list[str],
                     cached: Path | None = None) -> None:
    """``repo`` at ``commit`` with exactly these patches, in a tree that is only here to be built.

    A tree on another commit, or with other patches, is cleaned first. What was changed in it, by an earlier patch
    or by hand, goes into git's stash there, so nothing is lost.
    """
    wanted = {"commit": commit, "patches": {name: sha256_file(folder / name) for name in names}}
    note = target / ".git" / PATCHED
    if not ctx.runner.dry_run and note.parent.is_dir():
        try:
            same = json.loads(note.read_text(encoding="utf-8")) == wanted
        except (OSError, ValueError):
            same = False
        if not same and output(["git", "-C", str(target), "status", "--porcelain"]):
            say(f"  {target.name}: setting its earlier changes aside (git stash)")
            run_git(ctx, "-c", "user.name=local-coworker", "-c", "user.email=local-coworker@localhost", "stash", "push",
                    "--quiet", "--include-untracked", "-m", "before Local Coworker's update", cwd=target)
    checkout_at(ctx, repo, commit, target, cached)
    apply_patches(ctx, target, folder, names)
    if not ctx.runner.dry_run and note.parent.is_dir():
        note.write_text(json.dumps(wanted, indent=1) + "\n", encoding="utf-8")


def find_local(folder: Path, name: str, size: int, sha256: str | None) -> Path | None:
    """A local copy of a wanted file under ``folder``.

    With a pinned checksum, any file of the right size is a candidate and the
    checksum decides, so a renamed copy is found and a wrong one is refused.
    Without one, only a file with exactly the wanted name and size is accepted.
    """
    patterns = [name, name + "*", "*.gguf", "*.gguf_file"] if sha256 else [name]
    seen = set()
    for pattern in patterns:
        for found in folder.rglob(pattern):
            try:
                real = found.resolve()
                if real in seen or not real.is_file() or real.stat().st_size != size:
                    continue
            except OSError:
                continue
            seen.add(real)
            if not sha256:
                return real
            say(f"  checking {real.name} against the pinned checksum ...")
            if sha256_file(real) == sha256:
                return real
    return None


def _progress(name: str):
    last = {"shown": -1}

    def show(done, total):
        if not total:
            return
        percent = int(done * 100 / total)
        if percent != last["shown"] and (percent % 5 == 0 or percent == 100):
            last["shown"] = percent
            say(f"    {name}: {percent:3d}%  {human(done)} of {human(total)}")
    return show


def verified(ctx: Context, target: Path, sha256: str) -> bool:
    """True when ``target`` is known to hold ``sha256``. A file is hashed once, then remembered
    by size and modification time, so repeated runs do not re-read tens of gigabytes."""
    state = ctx.state()
    known = (state.get("verified") or {}).get(str(target))
    try:
        info = target.stat()
    except OSError:
        return False
    stamp = [sha256, info.st_size, int(info.st_mtime)]
    if known == stamp:
        return True
    say(f"  checking {target.name} against the pinned checksum ...")
    if sha256_file(target) != sha256:
        return False
    state.setdefault("verified", {})[str(target)] = stamp
    ctx.save_state(state)
    return True


def fetch_file(ctx: Context, repo: str, revision: str, item: dict, target: Path) -> None:
    """Put one file at ``target``: keep a good copy, link a local one, else download with resume.

    Whenever a checksum is pinned the file is checked against it, wherever it came from.
    """
    name, sha256 = target.name, item.get("sha256") or None
    if not re.fullmatch(r"[\w][\w.+-]*", name):
        raise CoworkerError(f"refusing the file name {safe_text(name)!r}: only letters, digits, dot, dash, plus and "
                       "underscore are accepted")
    if not ctx.runner.dry_run and target.exists() and target.stat().st_size == item["bytes"]:
        if not sha256 or verified(ctx, target, sha256):
            say(f"  have {name}")
            return
        warn(f"{name} is the right size but not the pinned file; fetching it again")
        target.unlink()
    source_dir = ctx.options.get("models_from")
    if source_dir:
        local = find_local(Path(source_dir).expanduser(), item["path"].rsplit("/", 1)[-1], item["bytes"], sha256)
        if local is not None:
            say(f"  linking {name} from {local}" + (" (checksum verified)" if sha256 else " (same name and size)"))
            ctx.runner.link(local, target)
            return
    say(f"  downloading {name} ({human(item['bytes'])}) from {repo}")
    if ctx.runner.dry_run:
        ctx.runner.run(["curl", "-L", "-C", "-", "-o", target, huggingface.file_url(repo, item["path"], revision)])
        return
    download(huggingface.file_url(repo, item["path"], revision), target, size=item["bytes"], token=ctx.token(),
             progress=_progress(name), sha256=sha256)
    if sha256:
        say(f"    {name}: checksum verified")


def pinned_clone(ctx: Context, name: str, work: Path) -> Path:
    pin = ctx.pins[name]
    target = work / name
    run_git(ctx, "clone", "--filter=blob:none", "--no-checkout", pin["repo"], target)
    run_git(ctx, "checkout", "--detach", pin["commit"], cwd=target)
    return target


def plain_files(folder: Path):
    """Regular files under ``folder``, relative, skipping links and version-control folders."""
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if ".git" in relative.parts or path.is_symlink() or not path.is_file():
            continue
        if any((folder / Path(*relative.parts[:depth])).is_symlink() for depth in range(1, len(relative.parts))):
            continue
        yield relative


def copy_plain(source: Path, target: Path, budget: dict, limits: dict | None = None) -> None:
    """Copy ``source`` (a file or a folder) to ``target``. Links are never followed or kept."""
    limits = limits or SKILL_LIMITS
    if source.is_symlink():
        return
    files = [(source, target)] if source.is_file() else [(source / rel, target / rel) for rel in plain_files(source)]
    for origin, copy in files:
        budget["files"] += 1
        budget["bytes"] += origin.stat().st_size
        if budget["files"] > limits["files"] or budget["bytes"] > limits["bytes"]:
            raise CoworkerError(f"this is larger than it should be (over {limits['files']} files or "
                           f"{human(limits['bytes'])}); refusing it")
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin, copy)


# ------------------------------------------------------------------ newer versions of what is there
# What 1.0.x installed where a newer version followed: commit -> content(). It made no notes about its copies.
EARLIER = {"advanced-delegation": {
    "a2cd37a61a887b9f82125be046bb7e096e349610": "e52668447e8565ac8113f29ef5012bd86a3a816a514262ecf79f8a263d50f44d"}}
NOTES = ("UPSTREAM.md", ".hermes-catalog.json")      # where a copy says which version it is; not part of its content


def content(folder: Path) -> str:
    """One number for all files of a folder: it changes when any of them does. The files are counted the way git does
    it, so the number of a pinned commit can be worked out from its list of files alone."""
    total = hashlib.sha256()
    for name in sorted(plain_files(folder)):
        if name.name not in NOTES and "__pycache__" not in name.parts:
            data = (folder / name).read_bytes()
            blob = hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False)
            total.update(f"{name}\0{blob.hexdigest()}\n".encode())
    return total.hexdigest()


def version_here(folder: Path) -> str:
    """The commit a copy was made from, as it says itself, or ''."""
    for name in NOTES:
        page = folder / name
        found = re.search(r"\b[0-9a-f]{40}\b", page.read_text(encoding="utf-8", errors="replace")) if page.is_file() else None
        if found:
            return found.group()
    return ""


def remember(ctx: Context, folder: Path, pin: str, **more: str) -> None:
    """Note what was put into ``folder``, so that a later version can tell whether anybody changed it."""
    if not ctx.runner.dry_run:
        put_to_use(ctx, folder)
        _note(ctx, folder, {"pin": pin, "files": content(folder), **more, "skills": _forms_in_use(ctx, folder)})


def _note(ctx: Context, folder: Path, copy: dict) -> None:
    state = ctx.state()
    state.setdefault("copies", {})[str(folder.relative_to(ctx.root))] = copy
    ctx.save_state(state)


def patch_copy(ctx: Context, folder: Path, name: str) -> None:
    """Give the plugin in ``folder`` Local Coworker's patches for it. A copy nobody changed still counts as that after."""
    noted = (ctx.state().get("copies") or {}).get(str(folder.relative_to(ctx.root)))
    as_placed = noted is not None and folder.exists() and noted["files"] == content(folder)
    try:
        apply_patches(ctx, folder, ctx.project / "patches" / name, ctx.pins[name]["patches"])
    except CoworkerError as error:
        warn(f"{folder.name} was changed here, so Local Coworker's change to it is left out. {error}")
    if as_placed and not ctx.runner.dry_run:
        _note(ctx, folder, {**noted, "files": content(folder)})


def _forms_in_use(ctx: Context, folder: Path) -> dict[str, str]:
    """The skills in ``folder`` that are in use, each with the register's own number for it. That one counts more files
    than ``content`` does, so it is what says whether a skill may be put to use again."""
    register = skill_register(ctx)
    return {str(skill.relative_to(folder)): register.form(skill) for skill in register.found_in(folder)
            if register.known(ctx.root, skill)} if register else {}


def _use_again(ctx: Context, folder: Path, noted: dict) -> None:
    """In case a run was stopped before it got there, or the register was lost: a skill that is exactly as it was placed
    is in use again. One with a changed or added file is not, whatever its other files say."""
    register = skill_register(ctx)
    if register is None:
        return
    if "skills" not in noted:           # placed before this was noted: what is in use now says it as well
        _note(ctx, folder, {**noted, "skills": _forms_in_use(ctx, folder)})
        return
    deleted = register.read(ctx.root).get("deleted") or {}      # the user took it out, and something put it back
    register.save(ctx.root, [skill for skill in register.found_in(folder) if not register.known(ctx.root, skill)
                             and register.form(skill) == noted["skills"].get(str(skill.relative_to(folder)))
                             and register.form(skill) not in deleted])


def skill_register(ctx: Context):
    """Hermes's module that knows which skills are in use, or None for a Hermes that has none (and in a dry run)."""
    page = ctx.checkout / "agent" / "skill_register.py"
    if ctx.runner.dry_run or not page.is_file():
        return None
    spec = importlib.util.spec_from_file_location("local_coworker_skill_register", page)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def put_to_use(ctx: Context, folder: Path) -> None:
    """The skills in ``folder`` were placed by the installer just now, so the agent may use them. Nothing else calls
    this: a skill that got there in another way waits for the user, see docs/guides/skills.md."""
    register = skill_register(ctx)
    if register and folder.is_dir():
        register.save(ctx.root, register.found_in(folder))


def take_out(ctx: Context, folder: Path) -> None:
    """Delete a folder that the installer had placed, at the user's word: a copy of its skills that a command puts back later
    is not in use."""
    register = skill_register(ctx)
    skills = {skill: register.form(skill) for skill in register.found_in(folder)} if register else {}
    shutil.rmtree(folder)
    for skill, was in skills.items():
        register.forget(ctx.root, skill, was, skills_of(ctx.root, register))


def skills_of(home: Path, register) -> list[Path]:
    """The skills of the install or of a profile, with those of its plugins."""
    return [skill for folder in (home / "skills", *home.glob("plugins/*/skills")) for skill in register.found_in(folder)]


def skill_bundles(home: Path) -> list[Path]:
    """The files that start several skills with one command. Their instructions go to the model, so the same rule holds."""
    return sorted(page for ending in ("yaml", "yml") for page in home.glob(f"skill-bundles/*.{ending}"))


def standing(ctx: Context, folder: Path, pin: str) -> str:
    """How a skill or plugin that is there compares with ``pin``: "current"; "older", Local Coworker's own copy that
    nobody changed, which a newer one may replace; or "theirs", changed here or put there by somebody else.

    A copy without a note, from before 1.5.0, may have been edited. It is never taken for Local Coworker's own
    unless its files are exactly those of a version that was installed then."""
    if folder.is_symlink():
        return "theirs"
    here, noted = version_here(folder), (ctx.state().get("copies") or {}).get(str(folder.relative_to(ctx.root)))
    if noted is None:
        if pin == content(folder) and not ctx.runner.dry_run:       # nobody placed it just now, so nothing is put to use
            _note(ctx, folder, {"pin": pin, "files": pin, "skills": _forms_in_use(ctx, folder)})
        if here in ("", pin):
            return "current"
        return "older" if EARLIER.get(folder.name, {}).get(here) == content(folder) else "theirs"
    as_placed = noted["files"] == content(folder)
    if pin in (here, noted["pin"]):
        if as_placed:
            _use_again(ctx, folder, noted)
        return "current"
    return "older" if here in ("", noted["pin"]) and as_placed else "theirs"


def swap(staged: Path, target: Path, work: Path) -> None:
    """Move a finished folder to ``target``. What was there goes to ``work``, a temporary folder."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        (work / "before").mkdir(exist_ok=True)
        os.replace(target, work / "before" / target.name)
    os.replace(staged, target)


def kept_theirs(folder: Path, again: str) -> None:
    say(f"  kept {folder.name}: it was changed here or comes from elsewhere. For this release's version, "
        f"move {folder} away and run: {again}")


def plugins_there(ctx: Context) -> set[str]:
    """The plugins in the install. Hermes's own describe themselves in plugin.yaml, portable ones in plugin.json."""
    return {page.parent.name for page in (ctx.root / "plugins").glob("*/plugin.*") if page.suffix in (".yaml", ".json")}


def to_switch_on(ctx: Context, names, there: set[str]) -> list[str]:
    """The plugins to turn on. A refresh leaves out those in ``there``: one that is off was turned off by the user."""
    return [name for name in names if not (ctx.options.get("refresh") and name in there)]


def tool_was_used(ctx: Context, tool: str) -> bool:
    """Whether the agent has called ``tool`` in any chat of this install. A tool in use is not turned off by an update."""
    chats = ctx.root / "state.db"
    if not chats.is_file():
        return False
    try:
        with closing(sqlite3.connect(f"file:{chats}?mode=ro", uri=True, timeout=30)) as db:
            return db.execute("SELECT 1 FROM messages WHERE tool_name = ? LIMIT 1", (tool,)).fetchone() is not None
    except sqlite3.Error:
        return False


def install_from_catalogue(ctx: Context, name: str, commit: str, there: set[str]):
    """One of Hermes's own plugins, at the commit pinned here, by Hermes's installer. Also over an older one."""
    on = to_switch_on(ctx, [name], there)
    return ctx.hermes("plugins", "install", name, "--ref", commit, "--enable" if on else "--no-enable", "--yes-deps",
                      *(["--force"] if name in there else []), check=False, capture=True)


def fetch_commit(ctx: Context, repo: str, commit: str, target: Path, sparse: list[str] | None = None) -> None:
    """Check out exactly ``commit`` of ``repo`` in ``target``, fetching only that commit
    and, with ``sparse``, only those folders (plus the files at the top)."""
    run_git(ctx, "init", "--quiet", target)
    run_git(ctx, "remote", "add", "origin", repo, cwd=target)
    if sparse:
        run_git(ctx, "sparse-checkout", "set", "--cone", *sparse, cwd=target)
    run_git(ctx, "fetch", "--quiet", "--depth", "1", "--filter=blob:none", "origin", commit, cwd=target)
    run_git(ctx, "-c", "advice.detachedHead=false", "checkout", "--quiet", "--detach", "FETCH_HEAD", cwd=target)
    if not ctx.runner.dry_run and current_commit(target) != commit:
        raise CoworkerError(f"{repo} did not give the pinned commit {commit[:12]}; nothing from it was installed")


def shell_word(path) -> str:
    """A path as one word of a command that Hermes will hand to a shell.

    Hermes quotes the {placeholders} itself and nothing else, so every path the
    installer writes into a command template is quoted here. Braces would be read as
    placeholders, which is why check_root refuses them in an install folder.
    """
    return shlex.quote(str(path))


def check_root(root: Path) -> None:
    """Refuse an install folder that cannot be written safely into command templates and INI files."""
    text = str(root)
    bad = sorted({ch for ch in text if ch in "{}\n\r\t\"'`$;&|<>*?!\\" or ord(ch) < 32})
    if bad:
        raise CoworkerError(f"the install folder {safe_text(text)!r} contains characters that would break the "
                       "commands and settings written for it (" + " ".join(repr(ch) for ch in bad) + "). "
                       "Choose a folder whose path has only letters, digits, spaces, / . _ and -")


def locked_environment(ctx: Context, venv: Path, pin: dict) -> None:
    """A virtual environment holding exactly the hash-locked packages. A marker written after a
    successful install is what counts as installed, so a failed pip run is retried, not trusted."""
    marker = venv / ".installed"
    lock = ctx.project / pin["lock"]
    wanted = sha256_file(lock) if lock.exists() else ""
    if marker.exists() and marker.read_text(encoding="utf-8").strip() == wanted:
        say("  environment already installed")
        return
    uv = ctx.uv() or ("uv" if ctx.runner.dry_run else None)
    if uv is None:
        raise CoworkerError("uv was not found. Hermes installs it under tools/; install Hermes first (`local-coworker add hermes`), "
                       "or install uv from https://docs.astral.sh/uv/")
    python = venv / "bin" / "python"
    if not python.exists():
        ctx.runner.run([uv, "venv", "--python", pin["python"], venv])
    ctx.runner.run([uv, "pip", "install", "--python", python, "--require-hashes", "-r", lock])
    ctx.runner.write(marker, wanted + "\n")
