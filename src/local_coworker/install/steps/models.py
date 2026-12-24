"""Setup steps: model files, how each is started, and which one does what."""

from __future__ import annotations

import os
import re

from ...handlers import doctor
from ...handlers.errors import CoworkerError
from ...llm import catalog, huggingface, launch_profiles, memory_fit, providers
from ...utils.system import safe_text, say, step, warn
from ..context import Context
from .common import fetch_file
from .engine import engine_facts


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
    models = state.setdefault("models", {})
    before = models.get(model["id"]) or {}
    if before.get("files") == record["files"]:
        # Installed again: what the user chose and what was measured for it stand.
        record.update({key: before[key] for key in ("tools", "max_slots", "test", "cache_per_token", "cost_rule") if key in before})
        record["native_context"] = record["native_context"] or before.get("native_context", 0)
    models[model["id"]] = record
    ctx.save_state(state)
    return record


def model_from_link(ctx: Context, text: str) -> list[dict]:
    """Candidate models behind a pasted Hugging Face link, largest first, each with a verdict."""
    from ...llm import gguf
    link = huggingface.parse_link(text)
    # A branch can move between two requests. Read everything from the commit it points at now.
    link.revision = huggingface.resolve_revision(link.repo, link.revision, ctx.token())
    tree = huggingface.repo_tree(link.repo, link.revision, ctx.token())
    chosen = huggingface.choose(huggingface.groups(tree), link)
    if not chosen:
        raise CoworkerError(f"{link.repo} has no .gguf model files. Local Coworker runs GGUF models; "
                       "look for a repository whose name ends in -GGUF.")
    projector = (huggingface.projectors(tree) or [None])[0]
    tandem = bool(engine_facts(ctx)) or ctx.options.get("tandem", True)
    out = []
    for group in chosen:
        meta = {}
        try:
            meta = gguf.profile(gguf.read_remote(huggingface.file_url(link.repo, group.files[0]["path"], link.revision),
                                                 ctx.token()))
        except CoworkerError as error:
            warn(f"could not read the header of {safe_text(group.files[0]['path'])}: {error}")
        moe = bool(meta.get("experts")) if meta else None
        verdict = memory_fit.judge(group.total_bytes, ctx.hw, moe=moe, projector=bool(projector), tandem=tandem)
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


def set_up_models(ctx: Context) -> None:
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
            raise CoworkerError(f"'{model_id}' is not in Local Coworker's catalogue. Use a Hugging Face link for other models.")
        say(f"  {model['name']}")
        install_model(ctx, model, with_projector=vision)
    for text in links:
        candidates = model_from_link(ctx, text)
        group, _ = memory_fit.best_group(
            [huggingface.FileGroup(item["label"], item["files"], item["id"]) for item in candidates], ctx.hw,
            moe=candidates[0]["kind"] == "moe" if candidates[0]["kind"] != "unknown" else None,
            projector=bool(candidates[0]["projector"]),
            tandem=bool(engine_facts(ctx)) or (ctx.runner.dry_run and ctx.options.get("tandem", True)))
        if group is None:
            raise CoworkerError(f"nothing in {text} fits this machine and its free disk")
        model = next(item for item in candidates if item["files"] == group.files)
        known = catalog.by_id(model["id"])
        if known is not None and known["repo"] == model["repo"]:
            # The link names a model Local Coworker has run: use its tested file names and settings.
            say(f"  {known['name']} (in Local Coworker's catalogue)")
            install_model(ctx, known, with_projector=vision)
            continue
        say(f"  {model['name']}: {model['verdict'].text} ({model['verdict'].reason})")
        if model.get("chat_template") is False:
            warn(f"{model['id']} has no chat template in its file, so tool calls are unlikely to work")
        install_model(ctx, model, with_projector=vision)
    set_up_profiles(ctx)


def choose_roles(ctx: Context) -> dict:
    """The main model, the one that reads images and the worker, from what is installed.

    What the user chose stands. Without a choice the worker is the smallest suitable model, never
    a second large one.
    """
    state = ctx.state()
    models = state.get("models") or {}
    now = (doctor.read_config(ctx).get("model") or {}).get("default")
    choices = []
    for model_id, record in models.items():
        entry = catalog.by_id(model_id) or {}
        verdict = memory_fit.judge(record.get("bytes", 0), ctx.hw, moe=record.get("kind") == "moe",
                            projector=bool(record.get("projector")), tandem=bool(engine_facts(ctx)))
        choices.append({"id": model_id, "verdict": verdict, "vision": bool(record.get("projector")),
                        "bytes": record.get("bytes", 0), "roles": record.get("roles") or entry.get("roles", []),
                        "decode_tok_s": (entry.get("measured") or {}).get("decode_tok_s")})
    roles = memory_fit.assign_roles(choices)
    # Adding a model must not move the user to it: the main model stays until they change it.
    # What the settings say counts for more than what was noted here: `local-coworker model` writes only there.
    noted = (state.get("roles") or {}).get("default")
    kept = now if now in models and noted else noted
    default = ctx.options.get("default_model") or (kept if kept in models else None) or roles.get("default")
    if models and default not in models:
        raise CoworkerError(f"default model '{safe_text(str(default))}' is not installed")
    roles["default"] = default
    chosen = ctx.options.get("worker_model") or state.get("worker_model")
    if chosen == "main":
        roles["worker"] = default
    elif chosen in models:
        roles["worker"] = chosen
    elif ctx.options.get("worker_model"):
        raise CoworkerError(f"worker model '{safe_text(str(chosen))}' is not installed. `local-coworker list` shows what is.")
    return roles


def set_up_profiles(ctx: Context) -> None:
    """Write launch-profiles.json: how the installed models are started on this machine's engine."""
    engine = engine_facts(ctx)
    if engine is None and ctx.runner.dry_run and ctx.options.get("tandem", True):
        engine = {"name": "tandem.cpp", "tag": ctx.pins["tandem.cpp"]["engine_tag"], "commit": ""}
    engine = engine or launch_profiles.STOCK
    installed = []
    ram = ctx.hw.get("ram_bytes", 0)
    state = ctx.state()
    # A window the user chose stays chosen: it is kept in the state file and used again by
    # `local-coworker profiles`, `local-coworker refresh` and the next model that is added.
    if "context_window" in ctx.options:
        state["context_window"] = ctx.options["context_window"]
    requested = state.get("context_window")
    requested = int(requested) if str(requested or "").isdigit() else None
    chosen = ctx.options.get("context_window_for")
    if chosen:
        model_id, window = chosen
        if model_id not in (state.get("models") or {}):
            raise CoworkerError(f"'{safe_text(model_id)}' is not an installed model. `local-coworker list` shows them.")
        windows = state.setdefault("context_windows", {})
        if window is None:
            windows.pop(model_id, None)
        else:
            windows[model_id] = window
        # The limit belonged to the window that was tested.
        state["models"][model_id].pop("max_slots", None)
    if ctx.options.get("context_windows"):          # the installer's answer for each model
        state.setdefault("context_windows", {}).update(ctx.options["context_windows"])
    per_model = {name: int(value) for name, value in (state.get("context_windows") or {}).items()
                 if str(value).isdigit()}
    worker = choose_roles(ctx).get("worker") if state.get("models") else None
    for model_id, record in (state.get("models") or {}).items():
        moe = record.get("kind") == "moe"
        needs = record.get("engine") == "tandem" or (bool(record.get("projector")) and catalog.by_id(model_id) is None)
        if record.get("cost_rule") != launch_profiles.RULE and not ctx.runner.dry_run:
            record["cache_per_token"], native = _header_costs(ctx, record)
            record["native_context"] = record.get("native_context") or native
            record["cost_rule"] = launch_profiles.RULE
        installed.append({"id": model_id, "files": [{"bytes": record.get("bytes", 0)}], "moe": moe,
                          "projector_name": record.get("projector"), "needs_profile": needs,
                          "native_context": record.get("native_context", 0),
                          "cache_per_token": record.get("cache_per_token", 0), "worker": model_id == worker,
                          "test": record.get("test"), "tools": record.get("tools"), "max_slots": record.get("max_slots"),
                          "larger_than_ram": record.get("bytes", 0) > ram})
    if not ctx.runner.dry_run:
        ctx.save_state(state)
    doc = launch_profiles.build(ctx.hw, engine, installed, requested=requested, per_model=per_model)
    import json
    ctx.runner.write(ctx.runtime_dir / "launch-profiles.json", json.dumps(doc, indent=2) + "\n")
    for mid, entry in doc["models"].items():
        slots = int(entry.get("slots") or 1)
        if "window" not in entry:
            say(f"  {mid}: the context window Hermes plans for this machine, for one conversation at a time")
            continue
        say(f"  {mid}: context window {entry['window']:,} tokens"
            + (f" for each of {slots} conversations at once" if slots > 1 else "")
            + (" (estimated, not yet measured here)" if (entry.get("evidence") or {}).get("estimated") else " (measured)"))
    apply_reasoning(ctx)


def _header_costs(ctx: Context, record: dict) -> tuple[int, int]:
    """What one token of context costs for an installed model, and the context it was trained
    for, read from the header of its first file. (0, 0) when the file cannot be read."""
    from ...llm import gguf
    try:
        first = ctx.models_dir / str((record.get("files") or [""])[0]).rsplit("/", 1)[-1]
        header = gguf.profile(gguf.read_local(first.resolve()))
        return launch_profiles.cache_bytes_per_token(header), int(header.get("native_context") or 0)
    except (CoworkerError, OSError, ValueError, TypeError, IndexError):
        return 0, 0


def apply_reasoning(ctx: Context) -> None:
    """Per-model thinking level, from the catalogue, where none is set yet. `/effort <level>` in chat changes
    it for a session, `/effort <level> --global` and `local-coworker default MODEL --effort LEVEL` for good."""
    overrides = {}
    for model_id in ctx.state().get("models") or {}:
        level = ((catalog.by_id(model_id) or {}).get("reasoning") or {}).get("default")
        if level:
            overrides[model_id] = level
    if overrides:
        ctx.merge_config({"default": {"agent": {"reasoning_overrides": overrides}}})


# Values of `model.provider` that do not say the user picked a provider.
NO_PROVIDER = (None, "", "auto", "llamacpp")


def cloud_provider(ctx: Context, model: str) -> str:
    """The provider for a cloud model such as ``anthropic/claude-sonnet-4.6``, from the keys that are there.
    Hermes refuses to start without one: with "auto" it does not find a lone Anthropic key."""
    keys = {name for name, value in {**providers.read_env(ctx.root / ".env"), **os.environ}.items() if value}
    maker = model.split("/")[0].lower()
    for makers, variables, name in ((("anthropic",), ("ANTHROPIC_API_KEY",), "anthropic"),
                                    (("google", "gemini"), ("GEMINI_API_KEY", "GOOGLE_API_KEY"), "gemini")):
        if maker in makers and keys & set(variables):
            return name
    return "openrouter" if "OPENROUTER_API_KEY" in keys else "auto"


def mend_provider(ctx: Context) -> None:
    """Up to 1.5 every refresh gave the local provider to a cloud model as well, which then could not start."""
    model = doctor.read_config(ctx).get("model") or {}
    name = str(model.get("default") or "")
    if model.get("provider") == "llamacpp" and "/" in name and name not in (ctx.state().get("models") or {}):
        ctx.merge_config({"set": {"model": {"provider": cloud_provider(ctx, name)}}})
        say(f"  {name} is a cloud model: its provider is set to {cloud_provider(ctx, name)}")


MOST_WORKERS = 100
# What the main model is told about each route. The words written by earlier versions are replaced; a user's own stay.
SWARM_ROUTE = "The small worker model. Use it for every worker, unless the user names another model."
BASE_ROUTE = "The main model as a worker, only when the user asks for it. The GPU holds one large model at a time."
OLD_ROUTES = {"Small shared worker for parallel tasks.": SWARM_ROUTE,
              "Small shared worker for parallel tasks. Use it unless a part needs the main model.": SWARM_ROUTE,
              "The default parent model for this child.": BASE_ROUTE,
              "The main model for this child. Only one large model runs at a time.": BASE_ROUTE}


def other_route(model_id: str) -> str:
    return f"{model_id} as a worker, only when the user asks for it (the GPU swaps models)."


def current_route(route: dict) -> dict:
    words, model_id = str(route.get("description") or ""), str(route.get("model"))
    if words == f"{model_id} for this child (the GPU swaps models).":
        return {**route, "description": other_route(model_id)}
    return {**route, "description": OLD_ROUTES[words]} if words in OLD_ROUTES else route


def free_worker_count(ctx: Context, delegation: dict) -> dict:
    """The limit on workers, lifted once: the user says in the request how many there are, and the setting only
    stops a model that runs wild. Lifted from five, which Local Coworker set until 1.5, and from Hermes's own
    numbers. Any other number is a choice and stays, as does what is set afterwards."""
    state = ctx.state()
    if "worker_count" in state.get("chosen_once", []):
        return {}
    state.setdefault("chosen_once", []).append("worker_count")
    ctx.save_state(state)
    return {key: MOST_WORKERS for key, usual in (("max_concurrent_children", 10), ("oneshot_max_children", 2))
            if delegation.get(key) in (None, 5, usual)}


def mend_workers(ctx: Context) -> None:
    """An install made before gets the same on its next refresh or update."""
    if ctx.runner.dry_run or not (ctx.state().get("roles") or {}).get("worker"):
        return
    now = doctor.read_config(ctx).get("delegation") or {}
    patch = free_worker_count(ctx, now)
    if patch:
        say("  workers: you say in your request how many there are; the limit of five is gone")
    routes = ((now.get("backends") or {}).get("model_map") or {}).get("options") or []
    current = [current_route(route) for route in routes]
    if current != routes:
        patch["backends"] = {"model_map": {"options": current}}
    if patch:
        ctx.merge_config({"set": {"delegation": patch}})


def set_up_roles(ctx: Context) -> None:
    """Default model and delegation routes from what is installed."""
    step("Default model and worker routes")
    models = ctx.state().get("models") or {}
    if not models and ctx.runner.dry_run and (ctx.options.get("models") or ctx.options.get("model_links")):
        say("  would choose the default model, the one that reads images and the worker from what was installed")
        return
    if not models:
        cloud_default = ctx.options.get("cloud_default")
        if cloud_default:
            ctx.merge_config({"set": {"model": {"default": cloud_default, "provider": cloud_provider(ctx, cloud_default)}}})
            say(f"  main model: {cloud_default}, through {cloud_provider(ctx, cloud_default)}")
        else:
            say("  no local model installed: pick a model with `local-coworker model` after adding a key")
        return
    roles = choose_roles(ctx)
    default = roles["default"]
    model = doctor.read_config(ctx).get("model") or {}
    elsewhere = model.get("default") and model.get("provider") not in NO_PROVIDER and not ctx.options.get("default_model")
    patch: dict = {"set": {}} if elsewhere else {"set": {"model": {"default": default, "provider": "llamacpp"}}}
    say(f"  main model: {model['default']}, through {model['provider']}, as you chose. The local one is {default}" if elsewhere
        else f"  main model: {default}")
    if roles.get("eyes"):
        say(f"  reads images: {roles['eyes']}")
    worker = roles.get("worker")
    if worker and worker != default and not (ctx.root / "plugins" / "advanced-delegation" / "plugin.yaml").is_file():
        # The named routes come from an add-on. Without it Hermes's own setting sends every child to the worker.
        patch["set"]["delegation"] = {"provider": "llamacpp", "model": worker}
        patch["remove"] = ["delegation.backends.model_map", "delegation.backend"]
        say(f"  worker model: {worker}")
    elif worker and worker != default:
        routes = [{"name": "swarm", "description": SWARM_ROUTE,
                   "provider": "llamacpp", "model": worker},
                  {"name": "base", "description": BASE_ROUTE,
                   "provider": "llamacpp", "model": default}]
        # Routes that are already there keep their names and words, as long as their model is.
        existing = ((((doctor.read_config(ctx).get("delegation") or {}).get("backends") or {}).get("model_map") or {})
                    .get("options") or []) if not ctx.runner.dry_run else []
        routes += [current_route(route) for route in existing if route.get("name") not in ("swarm", "base")
                   and (route.get("provider") != "llamacpp" or route.get("model") in models)]
        taken = {route["name"] for route in routes}
        served = {route.get("model") for route in routes}
        for model_id in models:
            if model_id in served:
                continue
            # A short route name from the model's own name: "Qwen3.8-27B-UD-Q4_K_M" -> "qwen3-8-27b".
            name = re.sub(r"[^a-z0-9]+", "-", "-".join(model_id.lower().split("-")[:2])).strip("-") or "model"
            while name in taken:
                name += "-2"
            taken.add(name)
            routes.append({"name": name, "description": other_route(model_id),
                           "provider": "llamacpp", "model": model_id})
        patch["set"]["delegation"] = {
            "backend": "model_map", "backends": {"model_map": {"default": "swarm", "options": routes}}}
        patch["remove"] = ["delegation.provider", "delegation.model"]
        say(f"  worker model: {worker}; routes: {', '.join(route['name'] for route in routes)}")
    elif worker:
        say("  workers share the main model and wait for it when it is busy. A small worker model is faster: local-coworker add model")
        patch["remove"] = ["delegation.backends.model_map", "delegation.backend", "delegation.provider", "delegation.model"]
    if worker:
        patch["set"].setdefault("delegation", {}).update(free_worker_count(ctx, doctor.read_config(ctx).get("delegation") or {}))
    ctx.merge_config(patch)
    apply_reasoning(ctx)
    state = ctx.state()
    state["roles"] = dict(roles, default=default)
    if ctx.options.get("worker_model"):
        state["worker_model"] = ctx.options["worker_model"]
    ctx.save_state(state)
