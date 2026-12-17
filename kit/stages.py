"""Install stages. Each one is safe to repeat and says what it will do.

A stage reads its choices from ``ctx.options`` (filled by the questions or an
answers file), changes only what is missing, and records what it installed in
``kit-state.json``. With a dry-run runner nothing is changed.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path

from . import catalog, cloud, fit, hf, profiles
from .context import Context
from .util import KitError, download, human, output, say, sha256_file, step, warn, which

LAUNCH_SKILLS = ["engineering-loop", "obsidian", "project-brain"]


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
    if given:
        binary = Path(given).expanduser().resolve()
        if not ctx.runner.dry_run and not binary.is_file():
            raise KitError(f"--engine-binary {binary} does not exist")
        say(f"  using the engine at {binary}")
    else:
        hw = ctx.hw
        if not (hw["gpu"] and hw["gpu"]["vendor"] == "nvidia"):
            say("  no NVIDIA GPU: keeping Hermes's own engine. Models that need Tandem are not offered.")
            ctx.mark("engine", kind="stock")
            return
        missing = [tool for tool in ("cmake", "nvcc", "gcc", "git") if not hw["tools"].get(tool)]
        if missing:
            raise KitError("building the Tandem engine needs: " + ", ".join(missing) + ".\n"
                           "  Ubuntu: sudo apt install build-essential cmake nvidia-cuda-toolkit\n"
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
            ctx.runner.run(["cmake", "-S", source, "-B", build, *pin["cmake"], "-DCMAKE_CUDA_ARCHITECTURES=native"])
            ctx.runner.run(["cmake", "--build", build, "--target", "llama-server", "-j", str(hw["cores"])])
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
def _find_local(folder: Path, name: str, size: int) -> Path | None:
    """A file called ``name`` of ``size`` bytes somewhere under ``folder``."""
    for found in folder.rglob(name):
        try:
            real = found.resolve()
            if real.is_file() and real.stat().st_size == size:
                return real
        except OSError:
            continue
    # Some downloaders append a suffix, and a projector is usually renamed after
    # its model. A multi-megabyte file of exactly the same size is the same file.
    patterns = [name + "*"] + (["*.gguf", "*.gguf_file"] if size > (64 << 20) else [])
    for pattern in patterns:
        for found in folder.rglob(pattern):
            try:
                real = found.resolve()
                if real.is_file() and real.stat().st_size == size:
                    return real
            except OSError:
                continue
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


def fetch_file(ctx: Context, repo: str, revision: str, item: dict, target: Path) -> None:
    """Put one model file at ``target``: link a local copy, else download with resume."""
    name = target.name
    if target.exists() and target.stat().st_size == item["bytes"]:
        say(f"  have {name}")
        return
    source_dir = ctx.options.get("models_from")
    if source_dir:
        local = _find_local(Path(source_dir).expanduser(), item["path"].rsplit("/", 1)[-1], item["bytes"])
        if local is not None:
            say(f"  linking {name} from {local}")
            ctx.runner.link(local, target)
            return
    say(f"  downloading {name} ({human(item['bytes'])}) from {repo}")
    if ctx.runner.dry_run:
        ctx.runner.run(["curl", "-L", "-C", "-", "-o", target, hf.file_url(repo, item["path"], revision)])
        return
    download(hf.file_url(repo, item["path"], revision), target, size=item["bytes"], token=ctx.token(),
             progress=_progress(name))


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
            warn(f"could not read the header of {group.files[0]['path']}: {error}")
        moe = bool(meta.get("experts")) if meta else None
        verdict = fit.judge(group.total_bytes, ctx.hw, moe=moe, projector=bool(projector), tandem=tandem)
        out.append({"id": group.model_id if len(group.files) == 1 else re.sub(r"-\d{5}-of-\d{5}$", "", group.model_id),
                    "name": f"{link.repo.split('/')[-1]} {group.label}", "repo": link.repo, "revision": link.revision,
                    "files": [{"path": item["path"], "bytes": item["bytes"]} for item in group.files],
                    "projector": ({"path": projector["path"], "bytes": projector["bytes"]} if projector else None),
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
            projector=bool(candidates[0]["projector"]))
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
    for model_id, record in (ctx.state().get("models") or {}).items():
        moe = record.get("kind") == "moe"
        needs = record.get("engine") == "tandem" or (bool(record.get("projector")) and catalog.by_id(model_id) is None)
        installed.append({"id": model_id, "files": [{"bytes": record.get("bytes", 0)}], "moe": moe,
                          "projector_name": record.get("projector"), "needs_profile": needs,
                          "native_context": record.get("native_context", 0),
                          "larger_than_ram": record.get("bytes", 0) > ram})
    doc = profiles.build(ctx.hw, engine, installed)
    import json
    ctx.runner.write(ctx.runtime_dir / "launch-profiles.json", json.dumps(doc, indent=2) + "\n")
    estimated = [mid for mid, entry in doc["models"].items() if (entry.get("evidence") or {}).get("estimated")]
    if estimated:
        say("  estimated launch settings (not yet measured here): " + ", ".join(estimated))
    apply_reasoning(ctx)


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
    say(f"  saved to {ctx.root / '.env'} (mode 600): " + ", ".join(names))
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
    return skills


def stage_overlay(ctx: Context) -> None:
    step("Launchers, plugins, skills and checks")
    overlay = ctx.kit / "overlay"
    for script in sorted((overlay / "bin").iterdir()):
        ctx.runner.copy(script, ctx.root / "bin" / script.name, mode=0o755)
    ctx.runner.write(ctx.root / "bin" / "coworker", COWORKER, mode=0o755)
    ctx.runner.write(ctx.root / "bin" / ".launch-skills", ",".join(launch_skills(ctx)) + "\n")
    ctx.runner.copy(overlay / "plugins" / "project-brain", ctx.root / "plugins" / "project-brain")
    for skill in ("software-development/engineering-loop", "software-development/project-brain"):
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
             "append": {"plugins.enabled": ["project-brain"]}}
    if ctx.options.get("memory", True):
        patch["set"]["memory"] = {"provider": "project-brain"}
    ctx.merge_config(patch)
    if ctx.options.get("links", True):
        local_bin = Path.home() / ".local" / "bin"
        for name, script in (("hermes-coworker", "coworker"), ("coworker", "coworker"),
                             ("hermes-loop", "engineering-loop"), ("hermes-brain", "project-brain"),
                             ("kit", None)):
            source = ctx.kit / "kit.sh" if script is None else ctx.root / "bin" / script
            target = local_bin / name
            if target.exists() and not target.is_symlink():
                warn(f"{target} exists and is not a link; left alone")
                continue
            ctx.runner.link(source, target)
        if str(local_bin) not in os.environ.get("PATH", "").split(":"):
            warn(f"{local_bin} is not on your PATH. Add it, or call {ctx.root / 'bin' / 'coworker'} directly.")
    ctx.mark("overlay")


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
        patch["set"]["delegation"] = {
            "backend": "model_map", "max_concurrent_children": 5, "oneshot_max_children": 5,
            "backends": {"model_map": {"default": "swarm", "options": [
                {"name": "swarm", "description": "Small shared worker for parallel tasks.",
                 "provider": "llamacpp", "model": worker},
                {"name": "base", "description": "The default parent model for this child.",
                 "provider": "llamacpp", "model": default}]}}}
        say(f"  parallel workers: {worker}")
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


def stage_addons(ctx: Context) -> None:
    step("Workflow add-ons (Ponytail, Superpowers, Humanizer, Caveman, official plugins)")
    for name in ctx.pins["hermes-plugins"]:
        if (ctx.root / "plugins" / name).exists():
            say(f"  have plugin {name}")
            continue
        ctx.hermes("plugins", "install", name, "--enable", "--yes-deps", check=False)
    plugins, skills = ctx.root / "plugins", ctx.root / "skills" / "upstream"
    todo = [name for name, target in (("ponytail", plugins / "ponytail"), ("superpowers", plugins / "superpowers"),
                                      ("humanizer", skills / "humanizer-upstream"), ("caveman", skills / "caveman"))
            if not target.exists()]
    if not todo:
        say("  add-ons already present")
    if todo and ctx.runner.dry_run:
        for name in todo:
            _git(ctx, "clone", "--filter=blob:none", "--no-checkout", ctx.pins[name]["repo"], f"<tmp>/{name}")
    elif todo:
        with tempfile.TemporaryDirectory(dir=ctx.root / "cache") as tmp:
            work = Path(tmp)
            for name in todo:
                source = _pinned_clone(ctx, name, work)
                stamp = " · ".join(str(ctx.pins[name].get(key, "")) for key in ("repo", "tag", "commit")) + "\n"
                if name == "ponytail":
                    shutil.copytree(source, plugins / "ponytail", ignore=shutil.ignore_patterns(".git"))
                elif name == "superpowers":
                    target = plugins / "superpowers"
                    target.mkdir(parents=True)
                    for item in ("plugin.yaml", "__init__.py"):
                        shutil.copyfile(source / ".hermes-plugin" / item, target / item)
                    shutil.copytree(source / "skills", target / "skills")
                    # Upstream's example prints the whole environment. Keep the workflow,
                    # but never show a command that dumps secret values into a log.
                    skill = target / "skills" / "systematic-debugging" / "SKILL.md"
                    if skill.exists():
                        skill.write_text(re.sub(
                            r"^([ \t]*)printenv\b[^\n]*",
                            r"\1# Check only the names of required variables; never print their values.",
                            skill.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
                    shutil.copyfile(source / "LICENSE", target / "LICENSE")
                    (target / "UPSTREAM.md").write_text(stamp)
                else:
                    target = skills / ("humanizer-upstream" if name == "humanizer" else name)
                    target.mkdir(parents=True)
                    upstream = source / "SKILL.md" if name == "humanizer" else source / "skills" / name / "SKILL.md"
                    text = upstream.read_text(encoding="utf-8")
                    if name == "humanizer":
                        text = re.sub(r"^name: humanizer\s*$", "name: humanizer-upstream", text, count=1, flags=re.M)
                    (target / "SKILL.md").write_text(text, encoding="utf-8")
                    shutil.copyfile(source / "LICENSE", target / "LICENSE")
                    (target / "UPSTREAM.md").write_text(stamp)
                say(f"  installed {name} {ctx.pins[name].get('tag') or ctx.pins[name].get('version', '')}")
    ctx.merge_config({"set": {"plugins": {"entries": {"ponytail": {"allow_tool_override": False},
                                                       "superpowers": {"allow_tool_override": False}}}},
                      "append": {"plugins.enabled": ["ponytail", "superpowers", *ctx.pins["hermes-plugins"]]}})
    ctx.mark("addons")


# --------------------------------------------------------------------------- browser
def _mcp_probe(ctx: Context, call: tuple[str, str], server: list[str]) -> bool:
    checker = ctx.kit / "overlay" / "checks" / "mcp-call.py"
    done = ctx.runner.run(["python3", "-I", checker, "--call", call[0], call[1], "--", *server],
                          check=False, capture=True, quiet=True)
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
        ctx.runner.mkdir(home)
        ctx.runner.run([npm, "install", "--prefix", home, "--save-exact", f"{pin['npm']}@{pin['version']}"],
                       env={"PATH": f"{Path(node).parent}:{os.environ.get('PATH', '')}"})
    else:
        say("  Playwright MCP already installed")
    # Choose the browser by test. On Ubuntu 24.04 only a packaged browser can use its sandbox.
    chosen = ctx.options.get("browser_path")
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
        if cargo and tuple(int(part) for part in cargo.split(".")[:2]) < (1, 89):
            raise KitError(f"cargo {cargo} is too old for DeskDive, which needs 1.89. Run `rustup update`.")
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
def stage_voice(ctx: Context) -> None:
    step("Spoken replies (Qwen3-TTS)")
    pin = ctx.pins["qwen-tts"]
    if not which("uv") and not ctx.runner.dry_run:
        raise KitError("the voice engine needs uv. Hermes installs it under tools/; add it to PATH and retry.")
    home = ctx.root / "tools" / "qwen3-tts"
    venv = home / "venv"
    if not (venv / "bin" / "python").exists():
        ctx.runner.run(["uv", "venv", "--python", pin["python"], venv])
        # The default torch wheel may be built for a newer CUDA than the driver. Speech runs on
        # the CPU on purpose: the chat model fills the GPU.
        ctx.runner.run(["uv", "pip", "install", "--python", venv / "bin" / "python", pin["pypi"], *pin["extra"]])
    else:
        say("  voice environment already present")
    weights = ctx.root / "models" / "speech" / "Qwen3-TTS-12Hz-1.7B-Base"
    source = ctx.options.get("voice_weights")
    if source:
        ctx.runner.link(Path(source).expanduser(), weights)
    elif not weights.exists():
        tree = [] if ctx.runner.dry_run else hf.repo_tree(pin["weights"], "main", ctx.token())
        say(f"  downloading {pin['weights']} ({human(sum(item['bytes'] for item in tree))})")
        if ctx.runner.dry_run:
            ctx.runner.run(["curl", "-L", "-O", f"https://huggingface.co/{pin['weights']}/resolve/main/..."])
        for item in tree:
            download(hf.file_url(pin["weights"], item["path"]), weights / item["path"], size=item["bytes"],
                     token=ctx.token(), progress=_progress(item["path"]) if item["bytes"] > 50 << 20 else None)
    voices = ctx.root / "models" / "speech" / "voices"
    clip, words = ctx.options.get("voice_clip"), ctx.options.get("voice_words")
    if clip and words:
        ctx.runner.copy(Path(clip).expanduser(), voices / "default.wav")
        ctx.runner.write(voices / "default.txt", words.strip() + "\n")
    elif not (voices / "default.wav").exists():
        warn("Qwen3-TTS has no built-in voice. Record a clip of a few seconds, save it as "
             f"{voices / 'default.wav'}, and put its exact words in {voices / 'default.txt'}. "
             "Spoken replies stay silent until then.")
    command = (f"{venv / 'bin' / 'python'} {ctx.root / 'bin' / 'qwen3-tts-say.py'} "
               "--text-file {input_path} --out {output_path}")
    ctx.merge_config({"set": {"tts": {"provider": "qwen3-tts", "providers": {"qwen3-tts": {
        "type": "command", "command": command, "output_format": "wav", "timeout": 900}}}}})
    ctx.mark("voice")


# --------------------------------------------------------------------------- voice typing
def stage_listen(ctx: Context) -> None:
    step("Voice typing (local Whisper)")
    # Hermes ships the install hook for its own speech-to-text extra. Qwen3-TTS only speaks;
    # it cannot transcribe, so listening is a separate model.
    done = ctx.hermes("tools", "post-setup", "faster_whisper", check=False, capture=True)
    if done is not None and done.returncode != 0:
        raise KitError("Hermes could not install its local speech-to-text package:\n"
                       + (done.stdout or "").strip()[-600:])
    ctx.merge_config({"set": {"stt": {"enabled": True, "provider": "local",
                                      "local": {"model": ctx.options.get("listen_model", "base")}}}})
    if not ctx.runner.dry_run and not (which("arecord") or which("pw-record") or which("parecord")):
        warn("no recording tool was found. Voice typing needs a working microphone and PortAudio "
             "(Ubuntu: sudo apt install libportaudio2).")
    say("  in the chat, turn it on with /voice on. What you say becomes the message, so it can also")
    say("  steer the browser and the desktop.")
    ctx.mark("listen")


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
    "overlay": stage_overlay, "addons": stage_addons, "browser": stage_browser, "desktop": stage_desktop,
    "voice": stage_voice, "listen": stage_listen, "roles": stage_roles, "service": stage_service,
}
