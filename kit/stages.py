"""Install stages. Each one is safe to repeat and says what it will do.

A stage reads its choices from ``ctx.options`` (filled by the questions or an
answers file), changes only what is missing, and records what it installed in
``kit-state.json``. With a dry-run runner nothing is changed.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import tempfile
import zipfile
from pathlib import Path

from . import catalog, cloud, deps, fit, hf, profiles, selfupdate
from .context import Context
from .util import KitError, download, human, output, safe_text, say, sha256_file, step, warn, which

LAUNCH_SKILLS = ["engineering-loop", "obsidian", "project-brain", "agent-reach"]
LAUNCHERS = ["engineering-loop", "project-brain", "deskdive-local", "qwen3-tts-say.py"]


# --------------------------------------------------------------------------- git helpers
def _git(ctx: Context, *args, cwd=None, check=True, capture=False):
    return ctx.runner.run(["git", *args], cwd=cwd, check=check, capture=capture, quiet=capture)


def _head(path: Path) -> str:
    return output(["git", "-C", str(path), "rev-parse", "HEAD"])


def checkout_at(ctx: Context, repo: str, commit: str, target: Path, cached: Path | None = None) -> None:
    """A checkout of ``repo`` at ``commit`` in ``target``. ``cached`` reuses a prepared tree."""
    if target.joinpath(".git").exists() and _head(target) == commit:
        say(f"  {target.name}: already at {commit[:10]}")
        return
    if cached is not None:
        if not cached.is_dir():
            raise KitError(f"{cached} is not a directory")
        say(f"  {target.name}: copying the prepared tree at {cached}")
        ctx.runner.copy(cached, target)
        return
    if target.exists() and any(target.iterdir()) and not target.joinpath(".git").exists():
        raise KitError(f"{target} exists and is not a git checkout. Move it away and run again.")
    if not target.joinpath(".git").exists():
        _git(ctx, "clone", "--filter=blob:none", "--no-checkout", repo, target)
    else:
        _git(ctx, "fetch", "--filter=blob:none", "origin", commit, cwd=target, check=False)
    _git(ctx, "checkout", "--detach", commit, cwd=target)


def apply_patches(ctx: Context, target: Path, folder: Path, names: list[str]) -> None:
    """Apply each patch once. A patch that is already in the tree is skipped."""
    for name in names:
        patch = folder / name
        if not patch.exists():
            raise KitError(f"missing patch {patch}")
        if ctx.runner.dry_run:
            _git(ctx, "apply", patch, cwd=target)
            continue
        reverse = ctx.runner.run(["git", "apply", "--check", "--reverse", patch], cwd=target, check=False,
                                 capture=True, quiet=True)
        if reverse.returncode == 0:
            say(f"  patch already applied: {name}")
            continue
        forward = ctx.runner.run(["git", "apply", "--check", patch], cwd=target, check=False, capture=True, quiet=True)
        if forward.returncode != 0:
            raise KitError(f"{name} does not apply to {target} (is it on the pinned commit?):\n"
                           f"{(forward.stdout or '').strip()[-800:]}")
        _git(ctx, "apply", patch, cwd=target)
        say(f"  patch applied: {name}")


# --------------------------------------------------------------------------- hermes
def stage_hermes(ctx: Context) -> None:
    step("Hermes Agent")
    pin = ctx.pins["hermes-agent"]
    if ctx.checkout.joinpath(".git").exists() and ctx.hermes_bin.exists() and not ctx.runner.dry_run:
        head = _head(ctx.checkout)
        if head != pin["commit"]:
            warn(f"Hermes is at {head[:10]}, the kit is tested with {pin['commit'][:10]}. "
                 "Patches may not apply. `kit repin` moves it back.")
        else:
            say(f"  Hermes {pin['version']} is installed at {ctx.checkout}")
    else:
        for tool in ("git", "curl"):
            if not which(tool):
                raise KitError(f"{tool} is needed to install Hermes. Install it and run again.")
        if not _has_library("libatomic.so.1"):
            # Hermes would install this itself with sudo. This kit does not act as root, so it stops and says so.
            raise KitError("the Node.js runtime Hermes ships needs the system library libatomic.so.1, which is "
                           "missing here.\n  Ubuntu or Debian: sudo apt install libatomic1\n"
                           "  Fedora: sudo dnf install libatomic\nThen run this again.")
        cache = ctx.root / "cache" / "kit"
        installer = cache / f"hermes-install-{pin['commit'][:12]}.sh"
        if not ctx.runner.dry_run:
            cache.mkdir(parents=True, exist_ok=True)
            download(pin["installer_url"], installer)
            digest = sha256_file(installer)
            if digest != pin["installer_sha256"]:
                installer.unlink()
                raise KitError("the Hermes installer does not match the pinned checksum "
                               f"(got {digest[:16]}..., expected {pin['installer_sha256'][:16]}...). Nothing was run.")
        service = "--install-gateway-service" if ctx.options.get("service") else "--no-gateway-service"
        ctx.runner.run(["bash", installer, "--commit", pin["commit"], "--dir", ctx.checkout,
                        "--hermes-home", ctx.root, "--non-interactive", "--skip-computer-use", service],
                       env=ctx.env())
    apply_patches(ctx, ctx.checkout, ctx.kit / "patches" / "hermes-agent", pin["patches"])
    ctx.mark("hermes", commit=pin["commit"], version=pin["version"])


def _has_library(name: str) -> bool:
    """True when the dynamic linker knows ``name``, or when that cannot be asked (no ldconfig)."""
    for tool in ("ldconfig", "/sbin/ldconfig", "/usr/sbin/ldconfig"):
        listing = output([tool, "-p"]) if (which(tool) or Path(tool).exists()) else None
        if listing:
            return name in listing
    return True


# --------------------------------------------------------------------------- engine
def _engine_version(binary: Path) -> tuple[str, str]:
    text = output([binary, "--version"]) or ""
    if not text:
        # llama-server prints its version on stderr.
        import subprocess
        try:
            done = subprocess.run([str(binary), "--version"], capture_output=True, text=True, timeout=30)
            text = done.stdout + done.stderr
        except (OSError, subprocess.TimeoutExpired):
            text = ""
    found = re.search(r"build (\d+), commit ([0-9a-f]+)", text)
    return (f"b{found.group(1)}", found.group(2)) if found else ("", "")


def stage_engine(ctx: Context) -> None:
    step("Model engine (Tandem)")
    pin = ctx.pins["tandem.cpp"]
    given = ctx.options.get("engine_binary")
    hw = ctx.hw
    has_gpu = bool(hw.get("gpu") and hw["gpu"]["vendor"] == "nvidia")
    arch = ctx.options.get("cuda_arch")
    if given:
        binary = Path(given).expanduser().resolve()
        if not ctx.runner.dry_run and not binary.is_file():
            raise KitError(f"--engine-binary {binary} does not exist")
        say(f"  using the engine at {binary}")
    else:
        # --cuda-arch names the GPU generation to compile for, so the engine can be built on a
        # machine whose GPU is absent or different (a build server, CI). It is then built and
        # checked but not put into use here: without a GPU it cannot start.
        if arch and not re.fullmatch(r"\d{2,3}(;\d{2,3})*", str(arch)):
            raise KitError("--cuda-arch takes CUDA compute capabilities without the dot, such as 89, or 75;86;89")
        if not has_gpu and not arch:
            say("  no NVIDIA GPU: keeping Hermes's own engine. Models that need Tandem are not offered.")
            ctx.mark("engine", kind="stock")
            return
        lacking = [need for need in deps.missing(["engine"]) if has_gpu or need.get("command") != "nvidia-smi"]
        if lacking and not ctx.runner.dry_run:
            raise KitError("building the Tandem engine needs:\n" + deps.advice(lacking) + "\n"
                           "  Or run with --no-tandem to keep Hermes's own engine.")
        source = ctx.root / "engine" / "tandem.cpp"
        build = ctx.root / "engine" / "build"
        binary = build / "bin" / "llama-server"
        cached = ctx.options.get("tandem_source")
        checkout_at(ctx, pin["repo"], pin["commit"], source, Path(cached) if cached else None)
        names = list(pin["patches"])
        toolkit = hw.get("toolkit_cuda") or "0"
        if float(toolkit.split(".")[0] or 0) < 13:
            names = list(pin["patches_cuda_before_13"]) + names
        apply_patches(ctx, source, ctx.kit / "patches" / "tandem.cpp", names)
        if binary.exists() and _engine_version(binary)[0] == pin["engine_tag"] and not ctx.options.get("rebuild"):
            say(f"  engine already built: {binary}")
        else:
            ctx.runner.run(["cmake", "-S", source, "-B", build, *pin["cmake"],
                            f"-DCMAKE_CUDA_ARCHITECTURES={arch or 'native'}"])
            ctx.runner.run(["cmake", "--build", build, "--target", "llama-server", "-j", str(hw["cores"])])
    if not given and arch and not has_gpu and not ctx.runner.dry_run:
        if not binary.is_file():
            raise KitError(f"the build finished without producing {binary}")
        say(f"  built {binary} for CUDA architecture {arch} (CUDA toolkit {hw.get('toolkit_cuda') or 'unknown'}).\n"
            "  It was not started or put into use: this machine has no NVIDIA GPU to run it on.")
        return
    tag, commit = (pin["engine_tag"], pin["commit"][:9]) if ctx.runner.dry_run else _engine_version(binary)
    if not tag:
        raise KitError(f"{binary} did not report a build number. It is not a usable llama-server.")
    ctx.merge_config({"set": {"local_runtime": {"enabled": True, "engine_binary": str(binary),
                                                "engine_backend": "cuda", "engine_tag": tag}}})
    ctx.mark("engine", kind="tandem", binary=str(binary), tag=tag, commit=commit)


def engine_facts(ctx: Context) -> dict | None:
    fact = ctx.state().get("components", {}).get("engine") or {}
    if fact.get("kind") == "tandem":
        return {"name": "tandem.cpp", "tag": fact.get("tag", ""), "commit": fact.get("commit", "")}
    return None


# --------------------------------------------------------------------------- models
def _find_local(folder: Path, name: str, size: int, sha256: str | None) -> Path | None:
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


def _verified(ctx: Context, target: Path, sha256: str) -> bool:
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
        raise KitError(f"refusing the file name {safe_text(name)!r}: only letters, digits, dot, dash, plus and "
                       "underscore are accepted")
    if not ctx.runner.dry_run and target.exists() and target.stat().st_size == item["bytes"]:
        if not sha256 or _verified(ctx, target, sha256):
            say(f"  have {name}")
            return
        warn(f"{name} is the right size but not the pinned file; fetching it again")
        target.unlink()
    source_dir = ctx.options.get("models_from")
    if source_dir:
        local = _find_local(Path(source_dir).expanduser(), item["path"].rsplit("/", 1)[-1], item["bytes"], sha256)
        if local is not None:
            say(f"  linking {name} from {local}" + (" (checksum verified)" if sha256 else " (same name and size)"))
            ctx.runner.link(local, target)
            return
    say(f"  downloading {name} ({human(item['bytes'])}) from {repo}")
    if ctx.runner.dry_run:
        ctx.runner.run(["curl", "-L", "-C", "-", "-o", target, hf.file_url(repo, item["path"], revision)])
        return
    download(hf.file_url(repo, item["path"], revision), target, size=item["bytes"], token=ctx.token(),
             progress=_progress(name), sha256=sha256)
    if sha256:
        say(f"    {name}: checksum verified")


def install_model(ctx: Context, model: dict, with_projector: bool = True) -> dict:
    """Install one model (a catalogue entry or one built from a link). Returns its state record."""
    revision = model.get("revision", "main")
    for item in model["files"]:
        fetch_file(ctx, model["repo"], revision, item, ctx.models_dir / item["path"].rsplit("/", 1)[-1])
    projector_name = None
    projector = model.get("projector")
    if projector and with_projector:
        projector_name = projector.get("local") or f"mmproj-{model['id']}.gguf"
        fetch_file(ctx, projector.get("repo", model["repo"]), revision, projector, ctx.assets_dir / projector_name)
    record = {"repo": model["repo"], "revision": revision, "files": [item["path"] for item in model["files"]],
              "bytes": sum(item["bytes"] for item in model["files"]), "kind": model.get("kind", "unknown"),
              "projector": projector_name, "engine": model.get("engine", "any"),
              "roles": model.get("roles", []), "native_context": model.get("native_context", 0)}
    state = ctx.state()
    state.setdefault("models", {})[model["id"]] = record
    ctx.save_state(state)
    return record


def model_from_link(ctx: Context, text: str) -> list[dict]:
    """Candidate models behind a pasted Hugging Face link, largest first, each with a verdict."""
    from . import gguf
    link = hf.parse_link(text)
    # A branch can move between two requests. Read everything from the commit it points at now.
    link.revision = hf.resolve_revision(link.repo, link.revision, ctx.token())
    tree = hf.repo_tree(link.repo, link.revision, ctx.token())
    chosen = hf.choose(hf.groups(tree), link)
    if not chosen:
        raise KitError(f"{link.repo} has no .gguf model files. The kit runs GGUF models; "
                       "look for a repository whose name ends in -GGUF.")
    projector = (hf.projectors(tree) or [None])[0]
    tandem = bool(engine_facts(ctx)) or ctx.options.get("tandem", True)
    out = []
    for group in chosen:
        meta = {}
        try:
            meta = gguf.profile(gguf.read_remote(hf.file_url(link.repo, group.files[0]["path"], link.revision),
                                                 ctx.token()))
        except KitError as error:
            warn(f"could not read the header of {safe_text(group.files[0]['path'])}: {error}")
        moe = bool(meta.get("experts")) if meta else None
        verdict = fit.judge(group.total_bytes, ctx.hw, moe=moe, projector=bool(projector), tandem=tandem)
        out.append({"id": group.model_id if len(group.files) == 1 else re.sub(r"-\d{5}-of-\d{5}$", "", group.model_id),
                    "name": f"{link.repo.split('/')[-1]} {group.label}", "repo": link.repo, "revision": link.revision,
                    "files": [{"path": item["path"], "bytes": item["bytes"], "sha256": item.get("sha256", "")}
                              for item in group.files],
                    "projector": ({"path": projector["path"], "bytes": projector["bytes"],
                                   "sha256": projector.get("sha256", "")} if projector else None),
                    "kind": "moe" if moe else ("dense" if moe is False else "unknown"),
                    "engine": "tandem" if verdict.needs_tandem else "any",
                    "native_context": meta.get("native_context", 0), "chat_template": meta.get("has_chat_template"),
                    "architecture": meta.get("architecture", ""), "verdict": verdict, "label": group.label})
    return out


def stage_models(ctx: Context) -> None:
    step("Models")
    wanted = ctx.options.get("models") or []
    links = ctx.options.get("model_links") or []
    if not wanted and not links:
        say("  no local model chosen")
        return
    vision = ctx.options.get("vision", True)
    ctx.runner.mkdir(ctx.models_dir)
    ctx.runner.mkdir(ctx.assets_dir)
    for model_id in wanted:
        model = catalog.by_id(model_id)
        if model is None:
            raise KitError(f"'{model_id}' is not in the kit's catalogue. Use a Hugging Face link for other models.")
        say(f"  {model['name']}")
        install_model(ctx, model, with_projector=vision)
    for text in links:
        candidates = model_from_link(ctx, text)
        group, _ = fit.best_group(
            [hf.FileGroup(item["label"], item["files"], item["id"]) for item in candidates], ctx.hw,
            moe=candidates[0]["kind"] == "moe" if candidates[0]["kind"] != "unknown" else None,
            projector=bool(candidates[0]["projector"]),
            tandem=bool(engine_facts(ctx)) or (ctx.runner.dry_run and ctx.options.get("tandem", True)))
        if group is None:
            raise KitError(f"nothing in {text} fits this machine and its free disk")
        model = next(item for item in candidates if item["files"] == group.files)
        known = catalog.by_id(model["id"])
        if known is not None and known["repo"] == model["repo"]:
            # The link names a model the kit has run: use its tested file names and settings.
            say(f"  {known['name']} (in the kit's catalogue)")
            install_model(ctx, known, with_projector=vision)
            continue
        say(f"  {model['name']}: {model['verdict'].text} ({model['verdict'].reason})")
        if model.get("chat_template") is False:
            warn(f"{model['id']} has no chat template in its file, so tool calls are unlikely to work")
        install_model(ctx, model, with_projector=vision)
    stage_profiles(ctx)


def stage_profiles(ctx: Context) -> None:
    """Write launch-profiles.json for the installed models on the Tandem engine."""
    engine = engine_facts(ctx)
    if engine is None and ctx.runner.dry_run and ctx.options.get("tandem", True):
        engine = {"name": "tandem.cpp", "tag": ctx.pins["tandem.cpp"]["engine_tag"], "commit": ""}
    if engine is None:
        return
    installed = []
    ram = ctx.hw.get("ram_bytes", 0)
    state = ctx.state()
    # A window the user chose stays chosen: it is kept in the state file and used again by
    # `kit profiles`, `kit refresh` and the next model that is added.
    if "context_window" in ctx.options:
        state["context_window"] = ctx.options["context_window"]
    requested = state.get("context_window")
    requested = int(requested) if str(requested or "").isdigit() else None
    chosen = ctx.options.get("context_window_for")
    if chosen:
        model_id, window = chosen
        if model_id not in (state.get("models") or {}):
            raise KitError(f"'{safe_text(model_id)}' is not an installed model. `kit list` shows them.")
        windows = state.setdefault("context_windows", {})
        if window is None:
            windows.pop(model_id, None)
        else:
            windows[model_id] = window
    per_model = {name: int(value) for name, value in (state.get("context_windows") or {}).items()
                 if str(value).isdigit()}
    for model_id, record in (state.get("models") or {}).items():
        moe = record.get("kind") == "moe"
        needs = record.get("engine") == "tandem" or (bool(record.get("projector")) and catalog.by_id(model_id) is None)
        if "cache_per_token" not in record and not ctx.runner.dry_run:
            record["cache_per_token"], native = _header_costs(ctx, record)
            record["native_context"] = record.get("native_context") or native
        installed.append({"id": model_id, "files": [{"bytes": record.get("bytes", 0)}], "moe": moe,
                          "projector_name": record.get("projector"), "needs_profile": needs,
                          "native_context": record.get("native_context", 0),
                          "cache_per_token": record.get("cache_per_token", 0),
                          "larger_than_ram": record.get("bytes", 0) > ram})
    if not ctx.runner.dry_run:
        ctx.save_state(state)
    doc = profiles.build(ctx.hw, engine, installed, requested=requested, per_model=per_model)
    import json
    ctx.runner.write(ctx.runtime_dir / "launch-profiles.json", json.dumps(doc, indent=2) + "\n")
    for mid, entry in doc["models"].items():
        say(f"  {mid}: context window {entry['window']:,} tokens"
            + (" (estimated, not yet measured here)" if (entry.get("evidence") or {}).get("estimated") else " (measured)"))
    apply_reasoning(ctx)


def _header_costs(ctx: Context, record: dict) -> tuple[int, int]:
    """What one token of context costs for an installed model, and the context it was trained
    for, read from the header of its first file. (0, 0) when the file cannot be read."""
    from . import gguf
    try:
        first = ctx.models_dir / str((record.get("files") or [""])[0]).rsplit("/", 1)[-1]
        header = gguf.profile(gguf.read_local(first.resolve()))
        return profiles.cache_bytes_per_token(header), int(header.get("native_context") or 0)
    except (KitError, OSError, ValueError, TypeError, IndexError):
        return 0, 0


def apply_reasoning(ctx: Context) -> None:
    """Per-model thinking level, from the catalogue. `/effort <level>` in chat changes it for a
    session, `/effort <level> --global` for good."""
    overrides = {}
    for model_id in ctx.state().get("models") or {}:
        level = ((catalog.by_id(model_id) or {}).get("reasoning") or {}).get("default")
        if level:
            overrides[model_id] = level
    if overrides:
        ctx.merge_config({"set": {"agent": {"reasoning_overrides": overrides}}})


# --------------------------------------------------------------------------- keys
def stage_keys(ctx: Context) -> None:
    step("Cloud model keys")
    keys = ctx.options.get("keys") or {}
    if not keys:
        say("  none given: the install is local only. Add one later with `kit add key`.")
        return
    updates = {}
    for pid, key in keys.items():
        item = cloud.provider(pid)
        problem = cloud.check_key(item, key)
        if problem:
            raise KitError(f"the {item['name']} key {problem}. Nothing was saved.")
        updates[item["env"]] = key
    names = cloud.set_env(ctx.root / ".env", updates, dry_run=ctx.runner.dry_run)
    say(f"  {'would save' if ctx.runner.dry_run else 'saved'} to {ctx.root / '.env'} (mode 600): " + ", ".join(names))
    ctx.mark("keys", providers=sorted(keys))


# --------------------------------------------------------------------------- overlay + config
COWORKER = """#!/usr/bin/env bash
# Daily launcher. Finds the install from its own location, so the folder can move.
set -euo pipefail
home="${HERMES_HOME:-$(cd -- "$(dirname -- "$(readlink -f -- "$0")")/.." && pwd -P)}"
export HERMES_HOME="$home"
export OBSIDIAN_VAULT_PATH="${OBSIDIAN_VAULT_PATH:-$HERMES_HOME/ObsidianVault}"
if (( $# == 0 )); then
  set -- --tui
fi
skills="$(cat "$HERMES_HOME/bin/.launch-skills" 2>/dev/null || true)"
exec "$HERMES_HOME/hermes-agent/.hermes/bin/hermes" ${skills:+--skills "$skills"} "$@"
"""


def launch_skills(ctx: Context) -> list[str]:
    skills = list(LAUNCH_SKILLS)
    # Keep skills the user added to the launcher themselves.
    try:
        current = (ctx.root / "bin" / ".launch-skills").read_text(encoding="utf-8").strip().split(",")
        skills += [name for name in current if name and name not in skills and re.fullmatch(r"[\w:.-]+", name)]
    except OSError:
        pass
    components = ctx.state().get("components", {})
    if "desktop" in components or "browser" in components or ctx.options.get("desktop") or ctx.options.get("browser"):
        skills.append("desktop-control")
    return list(dict.fromkeys(skills))   # each skill once, first position kept


def stage_overlay(ctx: Context) -> None:
    step("Launchers, plugins, skills and checks")
    overlay = ctx.kit / "overlay"
    for name in LAUNCHERS:
        ctx.runner.copy(overlay / "bin" / name, ctx.root / "bin" / name, mode=0o755)
    ctx.runner.write(ctx.root / "bin" / "coworker", COWORKER, mode=0o755)
    ctx.runner.write(ctx.root / "bin" / ".launch-skills", ",".join(launch_skills(ctx)) + "\n")
    for name in ("__init__.py", "brain.py", "plugin.yaml"):
        ctx.runner.copy(overlay / "plugins" / "project-brain" / name, ctx.root / "plugins" / "project-brain" / name)
    for skill in ("software-development/engineering-loop", "software-development/project-brain",
                  "research/agent-reach"):
        ctx.runner.copy(overlay / "skills" / skill, ctx.root / "skills" / skill)
    ctx.runner.copy(overlay / "checks", ctx.root / "checks")
    soul = ctx.root / "SOUL.md"
    if ctx.runner.dry_run or not soul.exists() or "Local coworker mode" not in soul.read_text(encoding="utf-8"):
        base = soul.read_text(encoding="utf-8") if soul.exists() else ""
        addition = (overlay / "SOUL.md").read_text(encoding="utf-8")
        marker = "## Local coworker mode"
        text = (base.rstrip() + "\n\n\n" + addition[addition.index(marker):]) if base else addition
        ctx.runner.write(soul, text, mode=0o600)
    ctx.runner.mkdir(ctx.root / "ObsidianVault" / "Projects")
    patch = {"set": {"model": {"provider": "llamacpp"}, "local_runtime": {"enabled": True},
                     "goals": {"max_turns": 8}, "terminal": {"lifetime_seconds": 300},
                     "code_execution": {"timeout": 300, "max_tool_calls": 50},
                     "plugins": {"entries": {"project-brain": {"allow_tool_override": False}}}},
             # Hermes asks "Help improve Hermes?" on a first run. A private local install answers
             # no for the user, unless they have already answered. `coworker setup telemetry` changes it.
             "default": {"telemetry": {"shared_metrics": {"enabled": False, "send": False}}},
             "append": {"plugins.enabled": ["project-brain"]}}
    if ctx.options.get("memory", True):
        patch["set"]["memory"] = {"provider": "project-brain"}
    ctx.merge_config(patch)
    if ctx.options.get("links", True):
        local_bin = Path.home() / ".local" / "bin"
        for name, script in (("hermes-coworker", "coworker"), ("coworker", "coworker"),
                             ("hermes-loop", "engineering-loop"), ("hermes-brain", "project-brain"),
                             ("kit", None)):
            source = selfupdate.stable_script(ctx.kit) if script is None else ctx.root / "bin" / script
            target = local_bin / name
            if target.exists() and not target.is_symlink():
                warn(f"{target} exists and is not a link; left alone")
                continue
            if target.is_symlink() and not ctx.options.get("force_links"):
                # A command that already points at another install stays with it. Replacing it
                # here would silently move `coworker` to this folder.
                points_at = Path(os.path.realpath(target))
                ours = any(base.resolve() in points_at.parents for base in (ctx.root, ctx.kit))
                if not ours and points_at.exists():
                    warn(f"{target} already points at {points_at}; left alone. "
                         "Use --force-links to point it at this install.")
                    continue
            ctx.runner.link(source, target)
        if str(local_bin) not in os.environ.get("PATH", "").split(":"):
            warn(f"{local_bin} is not on your PATH. Add it, or call {ctx.root / 'bin' / 'coworker'} directly.")
    ctx.mark("overlay")
    write_skill_map(ctx)


def stage_roles(ctx: Context) -> None:
    """Default model and delegation routes from what is installed."""
    step("Default model and worker routes")
    models = ctx.state().get("models") or {}
    if not models and ctx.runner.dry_run and (ctx.options.get("models") or ctx.options.get("model_links")):
        say("  would choose the default model, the one that reads images and the worker from what was installed")
        return
    if not models:
        cloud_default = ctx.options.get("cloud_default")
        if cloud_default:
            ctx.hermes("config", "set", "model.default", cloud_default)
        else:
            say("  no local model installed: pick a model with `coworker model` after adding a key")
        return
    choices = []
    for model_id, record in models.items():
        entry = catalog.by_id(model_id) or {}
        verdict = fit.judge(record.get("bytes", 0), ctx.hw, moe=record.get("kind") == "moe",
                            projector=bool(record.get("projector")), tandem=bool(engine_facts(ctx)))
        choices.append({"id": model_id, "verdict": verdict, "vision": bool(record.get("projector")),
                        "bytes": record.get("bytes", 0), "roles": record.get("roles") or entry.get("roles", []),
                        "decode_tok_s": (entry.get("measured") or {}).get("decode_tok_s")})
    roles = fit.assign_roles(choices)
    default = ctx.options.get("default_model") or roles.get("default")
    if default not in models:
        raise KitError(f"default model '{default}' is not installed")
    patch = {"set": {"model": {"default": default, "provider": "llamacpp"}}}
    say(f"  default model: {default}")
    if roles.get("eyes"):
        say(f"  reads images: {roles['eyes']}")
    worker = roles.get("worker")
    if worker and worker != default:
        routes = [{"name": "swarm", "description": "Small shared worker for parallel tasks.",
                   "provider": "llamacpp", "model": worker},
                  {"name": "base", "description": "The default parent model for this child.",
                   "provider": "llamacpp", "model": default}]
        taken = {"swarm", "base"}
        for model_id in models:
            if model_id in (worker, default):
                continue
            # A short route name from the model's own name: "Qwen3.8-27B-UD-Q4_K_M" -> "qwen3-8-27b".
            name = re.sub(r"[^a-z0-9]+", "-", "-".join(model_id.lower().split("-")[:2])).strip("-") or "model"
            while name in taken:
                name += "-2"
            taken.add(name)
            routes.append({"name": name, "description": f"{model_id} for this child (the GPU swaps models).",
                           "provider": "llamacpp", "model": model_id})
        patch["set"]["delegation"] = {
            "backend": "model_map", "max_concurrent_children": 5, "oneshot_max_children": 5,
            "backends": {"model_map": {"default": "swarm", "options": routes}}}
        say(f"  parallel workers: {worker}; routes: {', '.join(route['name'] for route in routes)}")
    ctx.merge_config(patch)
    apply_reasoning(ctx)
    state = ctx.state()
    state["roles"] = dict(roles, default=default)
    ctx.save_state(state)


# --------------------------------------------------------------------------- add-ons
def _pinned_clone(ctx: Context, name: str, work: Path) -> Path:
    pin = ctx.pins[name]
    target = work / name
    _git(ctx, "clone", "--filter=blob:none", "--no-checkout", pin["repo"], target)
    _git(ctx, "checkout", "--detach", pin["commit"], cwd=target)
    return target


def _build_addon(ctx: Context, name: str, source: Path, staged: Path) -> None:
    """Assemble one add-on in ``staged``. Nothing here touches the install."""
    stamp = " · ".join(str(ctx.pins[name].get(key, "")) for key in ("repo", "tag", "commit")) + "\n"
    if name == "ponytail":
        shutil.copytree(source, staged, ignore=shutil.ignore_patterns(".git"))
        return
    staged.mkdir(parents=True)
    if name == "superpowers":
        for item in ("plugin.yaml", "__init__.py"):
            shutil.copyfile(source / ".hermes-plugin" / item, staged / item)
        shutil.copytree(source / "skills", staged / "skills")
        # Upstream's example prints the whole environment. Keep the workflow,
        # but never show a command that dumps secret values into a log.
        skill = staged / "skills" / "systematic-debugging" / "SKILL.md"
        if skill.exists():
            skill.write_text(re.sub(
                r"^([ \t]*)printenv\b[^\n]*",
                r"\1# Check only the names of required variables; never print their values.",
                skill.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
    else:
        upstream = source / "SKILL.md" if name == "humanizer" else source / "skills" / name / "SKILL.md"
        text = upstream.read_text(encoding="utf-8")
        if name == "humanizer":
            text = re.sub(r"^name: humanizer\s*$", "name: humanizer-upstream", text, count=1, flags=re.M)
        (staged / "SKILL.md").write_text(text, encoding="utf-8")
    shutil.copyfile(source / "LICENSE", staged / "LICENSE")
    (staged / "UPSTREAM.md").write_text(stamp)


def stage_addons(ctx: Context) -> None:
    step("Workflow add-ons (Ponytail, Superpowers, Humanizer, Caveman, official plugins)")
    enabled = []
    for name, commit in ctx.pins["hermes-plugins"].items():
        if (ctx.root / "plugins" / name).exists():
            say(f"  have plugin {name}")
            enabled.append(name)
            continue
        done = ctx.hermes("plugins", "install", name, "--ref", commit, "--enable", "--yes-deps",
                          check=False, capture=True)
        if done is None or done.returncode == 0:
            enabled.append(name)
        else:
            warn(f"Hermes could not install its {name} plugin; it is left out. Retry with `kit add addons`.\n"
                 + (done.stdout or "").strip()[-400:])
    plugins, skills = ctx.root / "plugins", ctx.root / "skills" / "upstream"
    targets = {"ponytail": plugins / "ponytail", "superpowers": plugins / "superpowers",
               "humanizer": skills / "humanizer-upstream", "caveman": skills / "caveman"}
    todo = [name for name, target in targets.items() if not target.exists()]
    if not todo:
        say("  add-ons already present")
    if todo and ctx.runner.dry_run:
        for name in todo:
            _git(ctx, "clone", "--filter=blob:none", "--no-checkout", ctx.pins[name]["repo"], f"<tmp>/{name}")
    elif todo:
        (ctx.root / "cache").mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ctx.root / "cache") as tmp:
            work = Path(tmp)
            for name in todo:
                # Built beside the install and moved in with one rename, so an interrupted run
                # never leaves half an add-on for the next run to mistake for a finished one.
                staged = work / "staged" / name
                _build_addon(ctx, name, _pinned_clone(ctx, name, work), staged)
                targets[name].parent.mkdir(parents=True, exist_ok=True)
                os.replace(staged, targets[name])
                say(f"  installed {name} {ctx.pins[name].get('tag') or ctx.pins[name].get('version', '')}")
    enabled += [name for name in ("ponytail", "superpowers") if ctx.runner.dry_run or targets[name].exists()]
    ctx.merge_config({"set": {"plugins": {"entries": {"ponytail": {"allow_tool_override": False},
                                                       "superpowers": {"allow_tool_override": False}}}},
                      "append": {"plugins.enabled": enabled}})
    ctx.mark("addons")
    write_skill_map(ctx)


# --------------------------------------------------------------------------- skill packs
# What a skill written for claude.ai needs to be told when it runs on Hermes: its
# sandbox paths and two of its tools do not exist here.
CLAUDE_AI_NOTE = """
## Running on Hermes

This skill was written for claude.ai. On Hermes:

- There is no `/mnt` folder. Save files in the current working folder unless the user names another, and tell the user the full path where the text says to call `present_files`.
- `/mnt/skills/public/docx/SKILL.md` does not exist here. If a `docx` skill is listed, read it with `skill_view`. Otherwise write the document as Markdown, or build the .docx with `python-docx` when it is installed, and say which you did.
- Where the text says `web_fetch`, use `web_extract`.
"""
SKILL_LIMITS = {"files": 400, "bytes": 8 << 20}


def _plain_files(folder: Path):
    """Regular files under ``folder``, relative, skipping links and version-control folders."""
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if ".git" in relative.parts or path.is_symlink() or not path.is_file():
            continue
        if any((folder / Path(*relative.parts[:depth])).is_symlink() for depth in range(1, len(relative.parts))):
            continue
        yield relative


def _copy_plain(source: Path, target: Path, budget: dict, limits: dict | None = None) -> None:
    """Copy ``source`` (a file or a folder) to ``target``. Links are never followed or kept."""
    limits = limits or SKILL_LIMITS
    if source.is_symlink():
        return
    files = [(source, target)] if source.is_file() else [(source / rel, target / rel) for rel in _plain_files(source)]
    for origin, copy in files:
        budget["files"] += 1
        budget["bytes"] += origin.stat().st_size
        if budget["files"] > limits["files"] or budget["bytes"] > limits["bytes"]:
            raise KitError(f"this is larger than it should be (over {limits['files']} files or "
                           f"{human(limits['bytes'])}); refusing it")
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin, copy)


def _unpack_skill(archive: Path, target: Path, budget: dict) -> None:
    """Unpack a ``.skill`` file (a zip holding one skill). Paths that leave the folder are refused."""
    try:
        bundle = zipfile.ZipFile(archive)
    except (OSError, zipfile.BadZipFile) as error:
        raise KitError(f"{archive.name} is not a readable .skill archive: {error}")
    with bundle:
        entries = [item for item in bundle.infolist() if not item.is_dir()]
        names = [item.filename for item in entries]
        # Some tools wrap the skill in one folder. Take that folder as the skill.
        top = {name.split("/", 1)[0] for name in names}
        prefix = top.pop() + "/" if len(top) == 1 and all("/" in name for name in names) else ""
        for item in entries:
            name = item.filename[len(prefix):]
            parts = Path(name).parts
            link = (item.external_attr >> 16) & 0o170000 == 0o120000
            if not name or name.startswith("/") or ".." in parts or "\\" in name or link:
                raise KitError(f"{archive.name} holds an entry that is not a plain file inside the skill "
                               f"({safe_text(item.filename)!r}); refusing it")
            budget["files"] += 1
            budget["bytes"] += item.file_size
            if budget["files"] > SKILL_LIMITS["files"] or budget["bytes"] > SKILL_LIMITS["bytes"]:
                raise KitError(f"{archive.name} is larger than a skill should be; refusing it")
            copy = target / name
            copy.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(item) as stream:
                data = stream.read(SKILL_LIMITS["bytes"] + 1)
            if len(data) != item.file_size:
                raise KitError(f"{archive.name}: {safe_text(name)!r} is not the size the archive says; refusing it")
            copy.write_bytes(data)


def skill_name(text: str) -> str:
    """The ``name:`` in a SKILL.md's front matter, or '' when there is none."""
    head = re.match(r"---\s*\n(.*?)\n---\s*(\n|$)", text, flags=re.S)
    found = re.search(r"^name:\s*[\"']?([^\"'\n#]+?)[\"']?\s*$", head.group(1), flags=re.M) if head else None
    return found.group(1).strip() if found else ""


def build_skill(source: Path, pack: dict, spec: dict, staged: Path, stamp: str) -> None:
    """Assemble one skill of a pack in ``staged`` from the checkout at ``source``. Touches nothing else."""
    budget = {"files": 0, "bytes": 0}
    if spec.get("archive"):
        _unpack_skill(source / spec["archive"], staged, budget)
    else:
        base = source if spec.get("from", ".") == "." else source / spec["from"]
        if not base.is_dir():
            raise KitError(f"{spec['name']}: the folder {spec.get('from')} is not in the pinned commit")
        for entry in spec.get("keep") or sorted(item.name for item in base.iterdir() if item.name != ".git"):
            if (base / entry).exists():
                _copy_plain(base / entry, staged / entry, budget)
    page = staged / "SKILL.md"
    if not page.is_file():
        raise KitError(f"{spec['name']}: no SKILL.md was found, so this is not a skill")
    text = page.read_text(encoding="utf-8", errors="replace")
    if skill_name(text) != spec["name"]:
        raise KitError(f"{spec['name']}: its SKILL.md names itself {safe_text(skill_name(text))!r}; refusing it")
    note = CLAUDE_AI_NOTE.strip() if pack.get("written_for") == "claude.ai" else (
        "## Running on Hermes\n\n" + pack["hermes_note"] if pack.get("hermes_note") else "")
    if note and "## Running on Hermes" not in text:
        end = re.match(r"---\s*\n.*?\n---\s*\n", text, flags=re.S).end()
        page.write_text(text[:end].rstrip("\n") + "\n\n" + note + "\n\n" + text[end:].lstrip("\n"),
                        encoding="utf-8")
    licence = next((folder / name for folder in (source, source.parent)
                    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt") if (folder / name).is_file()), None)
    if licence and not (staged / "LICENSE").exists():
        shutil.copyfile(licence, staged / "LICENSE")
    (staged / "UPSTREAM.md").write_text(stamp, encoding="utf-8")


def _skill_elsewhere(ctx: Context, name: str, target: Path) -> Path | None:
    """A skill of this name that the install already has somewhere other than ``target``."""
    for page in (ctx.root / "skills").glob(f"**/{name}/SKILL.md"):
        if page.parent != target and len(page.relative_to(ctx.root / "skills").parts) <= 4:
            return page.parent
    return None


def _fetch_commit(ctx: Context, repo: str, commit: str, target: Path, sparse: list[str] | None = None) -> None:
    """Check out exactly ``commit`` of ``repo`` in ``target``, fetching only that commit
    and, with ``sparse``, only those folders (plus the files at the top)."""
    _git(ctx, "init", "--quiet", target)
    _git(ctx, "remote", "add", "origin", repo, cwd=target)
    if sparse:
        _git(ctx, "sparse-checkout", "set", "--cone", *sparse, cwd=target)
    _git(ctx, "fetch", "--quiet", "--depth", "1", "--filter=blob:none", "origin", commit, cwd=target)
    _git(ctx, "-c", "advice.detachedHead=false", "checkout", "--quiet", "--detach", "FETCH_HEAD", cwd=target)
    if not ctx.runner.dry_run and _head(target) != commit:
        raise KitError(f"{repo} did not give the pinned commit {commit[:12]}; nothing from it was installed")


def stage_skills(ctx: Context) -> None:
    packs = ctx.pins["skill-packs"]
    wanted = ctx.options.get("skill_packs") or list(packs)
    unknown = [name for name in wanted if name not in packs]
    if unknown:
        raise KitError(f"unknown skill pack: {', '.join(safe_text(name) for name in unknown)}. "
                       f"There are: {', '.join(packs)}")
    step("Skill packs (" + ", ".join(wanted) + ")")
    home = ctx.root / "skills" / "upstream"
    installed = list((ctx.state().get("components", {}).get("skills") or {}).get("installed") or [])
    for pack_name in wanted:
        pack = packs[pack_name]
        todo = []
        for spec in pack["skills"]:
            target = home / spec["name"]
            other = None if ctx.runner.dry_run else _skill_elsewhere(ctx, spec["name"], target)
            if target.joinpath("SKILL.md").exists():
                say(f"  have {spec['name']}")
                installed.append(spec["name"])
            elif other:
                say(f"  {spec['name']}: this install already has a skill of that name at {other}; left alone")
            else:
                todo.append(spec)
        if not todo:
            continue
        local = pack.get("source") == "hermes-optional"
        if ctx.runner.dry_run:
            if local:
                say(f"  would copy {', '.join(spec['name'] for spec in todo)} from Hermes's own optional skills")
            else:
                _fetch_commit(ctx, pack["repo"], pack["commit"], Path(f"<tmp>/{pack_name}"), pack.get("sparse"))
            continue
        (ctx.root / "cache").mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ctx.root / "cache") as tmp:
            if local:
                # Already on disk, at the commit Hermes is pinned to: nothing is fetched.
                source = ctx.checkout / "optional-skills"
                if not source.is_dir():
                    warn("this Hermes has no optional-skills folder; the hermes-optional pack was left out")
                    continue
                pin = ctx.pins["hermes-agent"]
                stamp = f"Hermes Agent optional-skills · {pin['commit']} · {pack.get('license', 'see LICENSE')}\n"
            else:
                source = Path(tmp) / "source"
                _fetch_commit(ctx, pack["repo"], pack["commit"], source, pack.get("sparse"))
                stamp = f"{pack['repo']} · {pack['commit']} · {pack.get('license', 'see LICENSE')}\n"
            for spec in todo:
                # Built beside the install and moved in with one rename, as the add-ons are.
                staged = Path(tmp) / "staged" / spec["name"]
                build_skill(source, pack, spec, staged, stamp)
                (home / spec["name"]).parent.mkdir(parents=True, exist_ok=True)
                os.replace(staged, home / spec["name"])
                installed.append(spec["name"])
                say(f"  installed {spec['name']} (from {pack_name}"
                    + ("" if local else f" at {pack['commit'][:10]}") + ")")
    ctx.mark("skills", installed=sorted(set(installed)))
    write_skill_map(ctx)


def remove_skills(ctx: Context) -> None:
    """Take out the skills the packs put in. A skill the user changed is still theirs to keep: only
    folders that carry the kit's UPSTREAM.md stamp are removed."""
    home = ctx.root / "skills" / "upstream"
    known = {spec["name"] for pack in ctx.pins["skill-packs"].values() for spec in pack["skills"]}
    for name in sorted(known):
        folder = home / name
        if folder.joinpath("UPSTREAM.md").is_file() and not folder.is_symlink():
            say(f"  removing {folder}")
            if not ctx.runner.dry_run:
                shutil.rmtree(folder)
    write_skill_map(ctx)


# --------------------------------------------------------------------------- plugin packs
PLUGIN_LIMITS = {"files": 3000, "bytes": 64 << 20}


def plugin_name(text: str) -> str:
    """The ``name:`` at the top level of a plugin.yaml, or ''."""
    found = re.search(r"^name:\s*[\"']?([^\"'\n#]+?)[\"']?\s*$", text, flags=re.M)
    return found.group(1).strip() if found else ""


def build_plugin(source: Path, pack: dict, staged: Path, stamp: str) -> None:
    """Assemble a pack's plugin in ``staged`` from the checkout at ``source``. Touches nothing else."""
    spec = pack["plugin"]
    base = source if spec.get("from", ".") == "." else source / spec["from"]
    if not base.is_dir():
        raise KitError(f"{spec['name']}: the folder {spec.get('from')} is not in the pinned commit")
    budget = {"files": 0, "bytes": 0}
    skip = set(spec.get("leave_out") or []) | {".git"}
    for entry in sorted(item.name for item in base.iterdir() if item.name not in skip):
        _copy_plain(base / entry, staged / entry, budget, PLUGIN_LIMITS)
    manifest = staged / "plugin.yaml"
    if not manifest.is_file() or not (staged / "__init__.py").is_file():
        raise KitError(f"{spec['name']}: no plugin.yaml and __init__.py were found, so this is not a Hermes plugin")
    named = plugin_name(manifest.read_text(encoding="utf-8", errors="replace"))
    if named != spec["name"]:
        raise KitError(f"{spec['name']}: its plugin.yaml names itself {safe_text(named)!r}; refusing it")
    licence = next((source / name for name in ("LICENSE", "LICENSE.md", "LICENSE.txt") if (source / name).is_file()), None)
    if licence and not (staged / "LICENSE").exists():
        shutil.copyfile(licence, staged / "LICENSE")
    (staged / "UPSTREAM.md").write_text(stamp, encoding="utf-8")


def sandbox_problem() -> str:
    """Why the bubblewrap sandbox would not start here, or '' if a trial run works."""
    import subprocess
    try:
        trial = subprocess.run(["bwrap", "--ro-bind", "/", "/", "--unshare-user", "--unshare-pid", "--dev", "/dev",
                                "--proc", "/proc", "true"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"bwrap could not be run ({error})"
    if trial.returncode == 0:
        return ""
    restricted = output(["sysctl", "-n", "kernel.apparmor_restrict_unprivileged_userns"]) == "1"
    return ("a trial sandbox did not start: " + (trial.stderr.strip().splitlines() or ["no message"])[-1]
            + ("\n  This system restricts unprivileged user namespaces (kernel.apparmor_restrict_unprivileged_userns=1, "
               "the default on Ubuntu 24.04 and later). The plugin's README explains how to allow them for bwrap: "
               "https://github.com/NousResearch/hermes-official-plugins/tree/main/bubblewrap" if restricted else ""))


def stage_plugins(ctx: Context) -> None:
    packs = ctx.pins["plugin-packs"]
    wanted = ctx.options.get("plugin_packs")
    if wanted is None:
        wanted = [name for name, pack in packs.items() if pack.get("default")]
    unknown = [name for name in wanted if name not in packs]
    if unknown:
        raise KitError(f"unknown plugin: {', '.join(safe_text(name) for name in unknown)}. "
                       f"There are: {', '.join(packs)}")
    step("Extra plugins (" + (", ".join(wanted) or "none chosen") + ")")
    installed = list((ctx.state().get("components", {}).get("plugins") or {}).get("installed") or [])
    for name in wanted:
        pack, target = packs[name], ctx.root / "plugins" / name
        skill_home = ctx.root / "skills" / "upstream"
        if pack.get("requires") and not ctx.runner.dry_run:
            # A plugin that changes how commands run is switched on only where it can work:
            # a sandbox that cannot start would leave the agent unable to run anything.
            lacking = deps.missing([pack["requires"]])
            problem = ("it needs:\n" + deps.advice(lacking)) if lacking else (
                sandbox_problem() if pack["requires"] == "sandbox" else "")
            if problem:
                raise KitError(f"{name} was not turned on, because it could not work here: {problem}\n"
                               "Nothing was changed.")
        if target.joinpath("plugin.yaml").exists():
            say(f"  have {name}")
        elif pack.get("catalog"):
            # One of Hermes's own plugins: installed by Hermes's installer, at the commit pinned here.
            done = ctx.hermes("plugins", "install", name, "--ref", pack["commit"], "--enable", "--yes-deps",
                              check=False, capture=True)
            if done is not None and done.returncode != 0:
                raise KitError(f"Hermes could not install its {name} plugin:\n" + (done.stdout or "").strip()[-600:])
            say(f"  installed {name} {pack.get('version', '')} (at {pack['commit'][:10]}, through Hermes's catalogue)")
        elif ctx.runner.dry_run:
            _fetch_commit(ctx, pack["repo"], pack["commit"], Path(f"<tmp>/{name}"), pack.get("sparse"))
        else:
            (ctx.root / "cache").mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=ctx.root / "cache") as tmp:
                source = Path(tmp) / "source"
                _fetch_commit(ctx, pack["repo"], pack["commit"], source, pack.get("sparse"))
                stamp = f"{pack['repo']} · {pack['commit']} · {pack.get('license', 'see LICENSE')}\n"
                staged = Path(tmp) / "staged" / name
                build_plugin(source, pack, staged, stamp)
                built = []
                for spec in pack.get("skills") or []:
                    where = skill_home / spec["name"]
                    other = _skill_elsewhere(ctx, spec["name"], where)
                    if where.joinpath("SKILL.md").exists() or other:
                        continue
                    build_skill(source, pack, spec, Path(tmp) / "skills" / spec["name"], stamp)
                    built.append(spec["name"])
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(staged, target)
                for skill in built:
                    (skill_home / skill).parent.mkdir(parents=True, exist_ok=True)
                    os.replace(Path(tmp) / "skills" / skill, skill_home / skill)
            say(f"  installed {name} {pack.get('version', '')} (at {pack['commit'][:10]})")
        patch = dict(pack.get("config") or {})
        patch["append"] = {**(patch.get("append") or {}), "plugins.enabled": [name]}
        ctx.merge_config(patch)
        if pack.get("env"):
            cloud.set_env(ctx.root / ".env", pack["env"], dry_run=ctx.runner.dry_run)
        if pack.get("note"):
            warn(pack["note"])
        installed.append(name)
    ctx.mark("plugins", installed=sorted(set(installed)))
    write_skill_map(ctx)


def remove_plugins(ctx: Context, names: list[str] | None = None) -> list[str]:
    """Take out plugins the packs put in: disabled, their settings undone, their files deleted.
    Only folders that carry the kit's UPSTREAM.md stamp are deleted."""
    packs = ctx.pins["plugin-packs"]
    removed = []
    for name in names or list(packs):
        if name not in packs:
            raise KitError(f"unknown plugin: {safe_text(name)}. There are: {', '.join(packs)}")
        pack, folder = packs[name], ctx.root / "plugins" / name
        ours = folder.joinpath("UPSTREAM.md").is_file() or (pack.get("catalog") and folder.is_dir())
        if not ours or folder.is_symlink():
            continue
        # Settings first: a sandbox back end must stop being the back end before its plugin goes.
        patch = dict(pack.get("unconfig") or {})
        patch["drop"] = {"plugins.enabled": [name]}
        ctx.merge_config(patch)
        say(f"  removing {folder}")
        if pack.get("catalog"):
            ctx.hermes("plugins", "remove", name, check=False, capture=True)
        if not ctx.runner.dry_run:
            if folder.is_dir():
                shutil.rmtree(folder)
            for spec in pack.get("skills") or []:
                skill = ctx.root / "skills" / "upstream" / spec["name"]
                if skill.joinpath("UPSTREAM.md").is_file() and not skill.is_symlink():
                    shutil.rmtree(skill)
        removed.append(name)
    write_skill_map(ctx)
    return removed


# --------------------------------------------------------------------------- one role for each skill
MAP_START = "<!-- kit:skill-map start. Written by `kit` from what is installed; your edits here are replaced. -->"
MAP_END = "<!-- kit:skill-map end -->"


def skill_map_text(root: Path) -> str:
    """The "which skill for which job" section, listing only what is installed under ``root``."""
    data = catalog.skill_map()
    lines = []
    for group in data["groups"]:
        found = [entry for entry in group["entries"] if any(root.glob(entry["present"]))]
        if not found:
            continue
        lines.append(f"- **{group['job']}:** " + "; ".join(f"`{entry['name']}` {entry['role']}" for entry in found) + ".")
    if not lines:
        return ""
    return "\n".join([MAP_START, "## Which skill for which job", "", data["intro"], "", *lines, MAP_END])


def write_skill_map(ctx: Context) -> None:
    """Put the current map into SOUL.md, replacing the one that is there. The rest of the file is kept."""
    soul = ctx.root / "SOUL.md"
    if ctx.runner.dry_run:
        say("  would refresh the 'which skill for which job' section of SOUL.md")
        return
    if not soul.is_file():
        return
    text = soul.read_text(encoding="utf-8")
    block = skill_map_text(ctx.root)
    pattern = re.compile(re.escape(MAP_START) + r".*?" + re.escape(MAP_END) + r"\n?", flags=re.S)
    rest = pattern.sub("", text).rstrip("\n")
    fresh = rest + ("\n\n" + block if block else "") + "\n"
    if fresh != text:
        ctx.runner.write(soul, fresh, mode=0o600)


# --------------------------------------------------------------------------- browser
def _mcp_probe(ctx: Context, call: tuple[str, str], server: list[str]) -> bool:
    checker = ctx.kit / "overlay" / "checks" / "mcp-call.py"
    try:
        done = ctx.runner.run(["python3", "-I", checker, "--call", call[0], call[1], "--", *server],
                              check=False, capture=True, quiet=True, timeout=120)
    except KitError:
        return False   # no answer in time counts as a browser that does not work here
    return done is not None and done.returncode == 0 and "isError\": true" not in (done.stdout or "")


def stage_browser(ctx: Context) -> None:
    step("Browser control (Playwright)")
    pin = ctx.pins["playwright-mcp"]
    node, npm = ctx.node_bin("node"), ctx.node_bin("npm")
    if not node or not npm:
        if ctx.runner.dry_run:
            node, npm = "node", "npm"
        else:
            raise KitError("Node.js was not found. Hermes normally ships it under tools/; install Node 20+ and retry.")
    home = ctx.root / "tools" / "playwright-mcp"
    cli = home / "node_modules" / "@playwright" / "mcp" / "cli.js"
    if not cli.exists():
        # `npm ci` installs exactly what the lock file lists and checks each package's integrity
        # hash. Install scripts are off: the kit uses a browser already on the machine.
        lock = ctx.kit / pin["lock"]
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
            if _mcp_probe(ctx, ("browser_navigate", '{"url":"about:blank"}'),
                          [*base, "--executable-path", candidate]):
                chosen = candidate
                break
        if not chosen and _mcp_probe(ctx, ("browser_navigate", '{"url":"about:blank"}'), base):
            chosen = ""  # Playwright's own browser works here
        elif not chosen:
            raise KitError(
                "no browser passed the test with its sandbox on. Install Brave or Google Chrome from its "
                "package (their system profile allows the sandbox on Ubuntu 24.04) and run `kit add browser`.")
    elif not chosen:
        chosen = (ctx.hw["browsers"] or [""])[0]
    args = [str(cli), "--headless", "--isolated"]
    if chosen:
        args += ["--executable-path", chosen]
    args += ["--output-dir", str(ctx.root / "workspace" / "playwright-mcp")]
    ctx.merge_config({"set": {"mcp_servers": {"playwright": {
        "command": node, "args": args, "enabled": True,
        # Runs arbitrary JavaScript with Playwright's own privileges.
        "tools": {"exclude": ["browser_run_code_unsafe"]}}}}})
    say(f"  browser: {chosen or 'the one Playwright ships'}")
    _desktop_glue(ctx)
    ctx.mark("browser", browser=chosen or "bundled")


def _desktop_glue(ctx: Context) -> None:
    """The skill and plugin that tell the model when and how to use the browser and desktop tools."""
    overlay = ctx.kit / "overlay"
    ctx.runner.copy(overlay / "skills" / "productivity" / "desktop-control",
                    ctx.root / "skills" / "productivity" / "desktop-control")
    ctx.runner.copy(overlay / "plugins" / "desktop-control", ctx.root / "plugins" / "desktop-control")
    ctx.merge_config({"set": {"plugins": {"entries": {"desktop-control": {"allow_gateway_injection": True}}}},
                      "append": {"plugins.enabled": ["desktop-control"]}})
    skills = launch_skills(ctx)
    if "desktop-control" not in skills:
        skills.append("desktop-control")
    ctx.runner.write(ctx.root / "bin" / ".launch-skills", ",".join(skills) + "\n")


# --------------------------------------------------------------------------- desktop
def stage_desktop(ctx: Context) -> None:
    step("Desktop control (DeskDive)")
    hw = ctx.hw
    if hw["display"] == "none":
        raise KitError("no display found. Desktop control needs a graphical session.")
    if hw["display"] == "wayland":
        warn("this is a native Wayland session: DeskDive can watch the screen but cannot click or type. "
             "Log in with an X11 session to drive the desktop.")
    pin = ctx.pins["deskdive"]
    target = ctx.root / "tools" / "deskdive" / "deskdive"
    given = ctx.options.get("deskdive_binary")
    if given:
        ctx.runner.copy(Path(given).expanduser(), target, mode=0o755)
    elif target.exists() and "--hud" in output([target, "mcp", "--help"]):
        say("  DeskDive already built")
    else:
        cargo = hw["tools"].get("cargo")
        if not cargo and not ctx.runner.dry_run:
            raise KitError("building DeskDive needs Rust 1.89 or newer. Install it from https://rustup.rs "
                           "and run `kit add desktop`.")
        need = tuple(int(part) for part in pin["min_cargo"].split("."))
        if cargo and tuple(int(part) for part in cargo.split(".")[:2]) < need:
            raise KitError(f"cargo {cargo} is too old for DeskDive, which needs {pin['min_cargo']}. Run `rustup update`.")
        source = ctx.root / "engine" / "DeskDive"
        cached = ctx.options.get("deskdive_source")
        checkout_at(ctx, pin["repo"], pin["commit"], source, Path(cached) if cached else None)
        apply_patches(ctx, source, ctx.kit / "patches" / "deskdive", pin["patches"])
        # The published binary needs a newer glibc than Ubuntu 24.04 has, so build it here.
        ctx.runner.run(["cargo", "build", "--release", "--locked"], cwd=source)
        ctx.runner.copy(source / "target" / "release" / "deskdive", target, mode=0o755)
        for notice in ("LICENSE-MIT", "LICENSE-APACHE", "NOTICE", "THIRD_PARTY_LICENSES"):
            if ctx.runner.dry_run or (source / notice).exists():
                ctx.runner.copy(source / notice, target.parent / notice)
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
    # Hermes starts MCP servers with a reduced environment, and expands ${VAR} at connect time.
    ctx.merge_config({"set": {"mcp_servers": {"deskdive": {
        "command": "/usr/bin/env",
        "args": ["DISPLAY=${DISPLAY}", "XAUTHORITY=${XAUTHORITY}", str(ctx.root / "bin" / "deskdive-local"), "mcp"],
        "enabled": True}}}})
    _desktop_glue(ctx)
    ctx.mark("desktop", commit=pin["commit"])


# --------------------------------------------------------------------------- voice
TTS_ENGINES = {
    "qwen3-tts": "Qwen3-TTS 1.7B: natural, copies a voice from a short clip. 4 GB, slower than real time on a CPU",
    "piper": "Piper: clear and fast on any CPU, about 80 MB with a voice",
    "kittentts": "KittenTTS: the smallest, 25 to 80 MB, for weak hardware",
}
ASR_ENGINES = {
    "nemotron": "Nemotron streaming 0.6B: English, punctuated, about 2 s per sentence on a CPU. 730 MB",
    "whisper-base": "Whisper base: many languages, light. 150 MB",
    "whisper-small": "Whisper small: many languages, more accurate. 500 MB",
    "whisper-medium": "Whisper medium: better again, slow without a spare GPU. 1.5 GB",
    "whisper-large-v3-turbo": "Whisper large-v3 turbo: the most accurate here. 1.6 GB, wants 6 GB of free memory",
}


def stage_voice(ctx: Context) -> None:
    engine = ctx.options.get("tts") or "qwen3-tts"
    if engine not in TTS_ENGINES:
        raise KitError(f"unknown speech engine '{engine}'. Choose from: " + ", ".join(TTS_ENGINES))
    if engine != "qwen3-tts":
        step(f"Spoken replies ({engine})")
        # Hermes ships and pins these two engines itself.
        done = ctx.hermes("tools", "post-setup", engine, check=False, capture=True)
        if done is not None and done.returncode != 0:
            raise KitError(f"Hermes could not install {engine}:\n" + (done.stdout or "").strip()[-600:])
        ctx.merge_config({"set": {"tts": {"provider": engine}}})
        ctx.mark("voice", engine=engine)
        return
    step("Spoken replies (Qwen3-TTS)")
    pin = ctx.pins["qwen-tts"]
    venv = ctx.root / "tools" / "qwen3-tts" / "venv"
    # The default torch wheel may target a newer CUDA than the driver. Speech runs on the CPU on
    # purpose: the chat model fills the GPU.
    _locked_venv(ctx, venv, pin)
    weights = ctx.root / "models" / "speech" / "Qwen3-TTS-12Hz-1.7B-Base"
    source = ctx.options.get("voice_weights")
    if source:
        ctx.runner.link(Path(source).expanduser(), weights)
    else:
        say(f"  {pin['weights']} at {pin['revision'][:10]} ({human(sum(item['bytes'] for item in pin['files']))})")
        # Every file, every run: complete files are skipped, so an interrupted download is finished.
        for item in pin["files"]:
            relative = Path(item["path"])
            if relative.is_absolute() or ".." in relative.parts:
                raise KitError(f"refusing the path {safe_text(item['path'])!r} pinned for {pin['weights']}")
            fetch_file(ctx, pin["weights"], pin["revision"], item, weights / relative)
    voices = ctx.root / "models" / "speech" / "voices"
    clip, words = ctx.options.get("voice_clip"), ctx.options.get("voice_words")
    if clip and words:
        ctx.runner.copy(Path(clip).expanduser(), voices / "default.wav")
        ctx.runner.write(voices / "default.txt", words.strip() + "\n")
    elif not (voices / "default.wav").exists():
        warn("Qwen3-TTS has no built-in voice. Record a clip of a few seconds, save it as "
             f"{voices / 'default.wav'}, and put its exact words in {voices / 'default.txt'}. "
             "Spoken replies stay silent until then.")
    command = (f"{_shell(venv / 'bin' / 'python')} {_shell(ctx.root / 'bin' / 'qwen3-tts-say.py')} "
               "--text-file {input_path} --out {output_path}")
    ctx.merge_config({"set": {"tts": {"provider": "qwen3-tts", "providers": {"qwen3-tts": {
        "type": "command", "command": command, "output_format": "wav", "timeout": 900}}}}})
    ctx.mark("voice", engine="qwen3-tts")


def _shell(path) -> str:
    """A path as one word of a command that Hermes will hand to a shell.

    Hermes quotes the {placeholders} itself and nothing else, so every path the
    kit writes into a command template is quoted here. Braces would be read as
    placeholders, which is why check_root refuses them in an install folder.
    """
    return shlex.quote(str(path))


def check_root(root: Path) -> None:
    """Refuse an install folder that cannot be written safely into command templates and INI files."""
    text = str(root)
    bad = sorted({ch for ch in text if ch in "{}\n\r\t\"'`$;&|<>*?!\\" or ord(ch) < 32})
    if bad:
        raise KitError(f"the install folder {safe_text(text)!r} contains characters that would break the "
                       "commands and settings written for it (" + " ".join(repr(ch) for ch in bad) + "). "
                       "Choose a folder whose path has only letters, digits, spaces, / . _ and -")


def _locked_venv(ctx: Context, venv: Path, pin: dict) -> None:
    """A virtual environment holding exactly the hash-locked packages. A marker written after a
    successful install is what counts as installed, so a failed pip run is retried, not trusted."""
    marker = venv / ".kit-installed"
    lock = ctx.kit / pin["lock"]
    wanted = sha256_file(lock) if lock.exists() else ""
    if marker.exists() and marker.read_text(encoding="utf-8").strip() == wanted:
        say("  environment already installed")
        return
    uv = ctx.uv() or ("uv" if ctx.runner.dry_run else None)
    if uv is None:
        raise KitError("uv was not found. Hermes installs it under tools/; install Hermes first (`kit add hermes`), "
                       "or install uv from https://docs.astral.sh/uv/")
    python = venv / "bin" / "python"
    if not python.exists():
        ctx.runner.run([uv, "venv", "--python", pin["python"], venv])
    ctx.runner.run([uv, "pip", "install", "--python", python, "--require-hashes", "-r", lock])
    ctx.runner.write(marker, wanted + "\n")


# --------------------------------------------------------------------------- voice typing
def _ffmpeg(ctx: Context) -> str:
    """Hermes ships ffmpeg; fall back to the system one."""
    found = sorted((ctx.root / "tools").glob("ffmpeg-*/bin/ffmpeg"))
    return str(found[-1]) if found else (which("ffmpeg") or "ffmpeg")


def stage_listen(ctx: Context) -> None:
    engine = ctx.options.get("asr") or "nemotron"
    if engine not in ASR_ENGINES:
        raise KitError(f"unknown speech recogniser '{engine}'. Choose from: " + ", ".join(ASR_ENGINES))
    # Qwen3-TTS only speaks. Listening is a separate model.
    if engine.startswith("whisper-"):
        step(f"Voice typing ({engine})")
        done = ctx.hermes("tools", "post-setup", "faster_whisper", check=False, capture=True)
        if done is not None and done.returncode != 0:
            raise KitError("Hermes could not install its local speech-to-text package:\n"
                           + (done.stdout or "").strip()[-600:])
        ctx.merge_config({"set": {"stt": {"enabled": True, "provider": "local",
                                          "local": {"model": engine[len("whisper-"):]}}}})
    else:
        step("Voice typing (Nemotron streaming ASR)")
        pin = ctx.pins["nemotron-asr"]
        venv = ctx.root / "tools" / "asr" / "venv"
        python = venv / "bin" / "python"
        _locked_venv(ctx, venv, pin)
        model = ctx.root / "models" / "speech" / "nemotron-asr"
        say(f"  model licence: {pin['licence']}")
        say(f"                 {pin['licence_url']}")
        for item in pin["files"]:
            fetch_file(ctx, pin["repo"], pin["revision"], item, model / item["path"])
        ctx.runner.copy(ctx.kit / "overlay" / "bin" / "nemo-asr.py", ctx.root / "bin" / "nemo-asr.py", mode=0o755)
        ctx.runner.copy(ctx.kit / "overlay" / "bin" / "dictation_text.py", ctx.root / "bin" / "dictation_text.py",
                        mode=0o644)
        dictionary = ctx.root / "voice-dictionary.txt"
        if ctx.runner.dry_run or not dictionary.exists():
            ctx.runner.write(dictionary, "# Words the recogniser gets wrong, one rule per line:  heard => written\n"
                                         "# hermes agent => Hermes Agent\n")
        command = (f"{_shell(python)} {_shell(ctx.root / 'bin' / 'nemo-asr.py')} --model-dir {_shell(model)} "
                   f"--ffmpeg {_shell(_ffmpeg(ctx))} --input {{input_path}} --out {{output_path}}")
        ctx.merge_config({"set": {"stt": {"enabled": True, "provider": "nemotron", "providers": {"nemotron": {
            "type": "command", "command": command, "output_format": "txt", "timeout": 120}}}}})
    if not ctx.runner.dry_run and not (which("arecord") or which("pw-record") or which("parecord")):
        warn("no recording tool was found. Voice typing needs a working microphone and PortAudio "
             "(Ubuntu: sudo apt install libportaudio2).")
    say("  in the chat, turn it on with /voice on. What you say becomes the message, so it can also")
    say("  steer the browser and the desktop.")
    ctx.mark("listen", engine=engine)


# --------------------------------------------------------------------------- traces
RELAY = """# Written by Local Coworker. Local trace log only: nothing leaves this machine.
version = 1

[[components]]
kind = "observability"
enabled = true

[components.config]
version = 4
enable_full_payloads = false

[components.config.atof]
enabled = true

[[components.config.atof.sinks]]
type = "file"
output_directory = "{directory}"
filename = "events.jsonl"
mode = "append"

[components.config.opentelemetry]
enabled = false
"""


def stage_traces(ctx: Context) -> None:
    step("Trace log (NVIDIA NeMo Relay, local file only)")
    # Hermes has Relay built in. This points it at a file sink inside the install and makes sure
    # no OpenTelemetry exporter is started. Even without full payloads a trace can hold prompts
    # and tool arguments, so the folder is private.
    directory = ctx.root / "logs" / "nemo-relay"
    config = ctx.root / "relay-plugins.toml"
    ctx.runner.mkdir(directory)
    if not ctx.runner.dry_run:
        os.chmod(directory, 0o700)
    ctx.runner.write(config, RELAY.format(directory=directory), mode=0o600)
    names = cloud.set_env(ctx.root / ".env", {"HERMES_NEMO_RELAY_PLUGINS_TOML": str(config),
                                               "OTEL_SDK_DISABLED": "true"}, dry_run=ctx.runner.dry_run)
    say(f"  {'would set' if ctx.runner.dry_run else 'set'} in .env: " + ", ".join(names))
    say(f"  events go to {directory / 'events.jsonl'}. Treat that file as sensitive.")
    ctx.mark("traces")


# --------------------------------------------------------------------------- service
def stage_service(ctx: Context) -> None:
    step("Start at login")
    if ctx.options.get("service"):
        ctx.hermes("gateway", "install", "--start-on-login", "--if-missing", check=False)
        ctx.mark("service")
    else:
        ctx.hermes("gateway", "install", "--decline", check=False)
        say("  not installed. The first `coworker` request starts the model server by itself.")


STAGES = {
    "hermes": stage_hermes, "engine": stage_engine, "models": stage_models, "keys": stage_keys,
    "overlay": stage_overlay, "addons": stage_addons, "skills": stage_skills, "plugins": stage_plugins, "browser": stage_browser, "desktop": stage_desktop,
    "voice": stage_voice, "listen": stage_listen, "traces": stage_traces, "roles": stage_roles,
    "service": stage_service,
}
