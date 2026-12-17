"""The questions asked at install time, and what to recommend."""

from __future__ import annotations

from . import catalog, cloud, fit, hf, llmfit, probe
from .util import human, KitError, pins, say, which

SPEED_ORDER = {"fast": 0, "medium": 1, "slow": 2, "very slow": 3, "-": 4}


def can_build_tandem(hw: dict) -> tuple[bool, str]:
    if not (hw["gpu"] and hw["gpu"]["vendor"] == "nvidia"):
        return False, "no NVIDIA GPU"
    missing = [tool for tool in ("cmake", "nvcc", "gcc", "git") if not hw["tools"].get(tool)]
    if missing:
        return False, "missing build tools: " + ", ".join(missing)
    return True, ""


def catalogue_rows(hw: dict, tandem: bool) -> list[dict]:
    """Every catalogue model with a verdict for this machine."""
    rows = []
    for model in catalog.models():
        total = sum(item["bytes"] for item in model["files"])
        verdict = fit.judge(total, hw, moe=model["kind"] == "moe", projector=bool(model.get("projector")), tandem=tandem)
        usable = verdict.runs and (tandem or model["engine"] != "tandem") and fit.fits_disk(catalog.total_bytes(model), hw)
        why = ""
        if model["engine"] == "tandem" and not tandem:
            why = "needs the Tandem engine"
        elif verdict.runs and not fit.fits_disk(catalog.total_bytes(model), hw):
            why = "not enough free disk"
        rows.append({"model": model, "bytes": total, "verdict": verdict, "usable": usable, "why": why})
    return rows


def recommend(rows: list[dict]) -> list[str]:
    """Up to two models: the fastest one that reads images, and a fallback that needs no special engine."""
    # A model that would crawl here is offered, never recommended: on a small
    # machine the better answer is a smaller model from Hugging Face.
    # Only a model that finished real tasks on the test host is recommended; the
    # rest are offered.
    usable = [row for row in rows if row["usable"] and not row["model"].get("label") and row["model"].get("proven")
              and row["verdict"].band != fit.DISK and row["verdict"].speed in ("fast", "medium")]
    if not usable:
        return []

    def rank(row):
        measured = (row["model"].get("measured") or {}).get("decode_tok_s") or 0
        return (0 if row["model"].get("proven") else 1,
                fit.ORDER[row["verdict"].band] if row["verdict"].speed != "fast" else 0,
                SPEED_ORDER[row["verdict"].speed], -measured, -row["bytes"])

    parents = [row for row in usable if "parent" in row["model"].get("roles", [])] or usable
    sighted = [row for row in parents if row["model"].get("projector")]
    first = min(sighted or parents, key=rank)
    chosen = [first["model"]["id"]]
    others = [row for row in parents if row is not first and row["model"]["engine"] == "any"]
    if first["model"]["engine"] == "tandem" and others:
        chosen.append(min(others, key=rank)["model"]["id"])
    return chosen


def row_label(row: dict) -> str:
    model, verdict = row["model"], row["verdict"]
    parts = [f"{model['name']:<26}", f"{human(catalog.total_bytes(model)):>9}",
             "reads images" if model.get("projector") else "text only  "]
    parts.append(f"{verdict.speed}: {verdict.text}" if row["usable"] else f"unavailable: {row['why'] or verdict.text}")
    if model.get("label"):
        parts.append(f"[{model['label']}]")
    return "  ".join(parts)


# Publishers whose GGUF conversions are widely used. Their repositories are listed first.
KNOWN_PUBLISHERS = ("unsloth", "bartowski", "lmstudio-community", "ggml-org", "qwen", "google", "meta-models",
                    "microsoft", "mistralai", "zai-org", "thinkingmachines", "deepseek-ai", "minimaxai", "nvidia",
                    "openbmb", "ibm-granite")
UNFILTERED_WORDS = ("uncensored", "abliterat", "heretic", "unfiltered", "nsfw", "jailbreak")
MIN_MODEL_BYTES = 1_500_000_000   # smaller .gguf files are adapters and draft heads, not chat models


def suggest_from_hf(hw: dict, token: str | None = None, query: str = "", want: int = 8, scan: int = 40,
                    tandem: bool = True, progress=say) -> list[dict]:  # noqa: D401
    """Trending GGUF repositories whose best file fits this machine.

    Known publishers come first; repositories whose name says the model was
    stripped of its safety training come last and carry that label. The first
    file's header is read (without downloading it) to tell a mixture-of-experts
    model from a dense one, which changes the verdict.
    """
    from . import gguf
    hits = hf.search(query, limit=scan, token=token)
    progress(f"  checking {len(hits)} repositories on Hugging Face against this machine ...")

    def order(hit):
        name = hit["repo"].lower()
        return (any(word in name for word in UNFILTERED_WORDS),
                name.split("/")[0] not in KNOWN_PUBLISHERS, -hit["downloads"])

    found = []
    for hit in sorted(hits, key=order):
        if len(found) >= want:
            break
        if hit["gated"] and not token:
            continue
        try:
            tree = hf.repo_tree(hit["repo"], token=token)
        except KitError:
            continue
        groups = [group for group in hf.groups(tree) if group.total_bytes >= MIN_MODEL_BYTES]
        if not groups:
            continue
        has_projector = bool(hf.projectors(tree))
        moe = None
        try:
            head = gguf.profile(gguf.read_remote(hf.file_url(hit["repo"], groups[-1].files[0]["path"]), token))
            moe = bool(head["experts"])
            if not head["has_chat_template"]:
                continue   # no chat template: tool calls will not work
        except KitError:
            pass
        runnable = []
        for group in groups:
            verdict = fit.judge(group.total_bytes, hw, moe=moe, projector=has_projector, tandem=tandem)
            if verdict.runs and verdict.band != fit.DISK and verdict.speed in ("fast", "medium") \
                    and fit.fits_disk(group.total_bytes, hw):
                runnable.append((group, verdict))
        if not runnable:
            continue

        def quality(pair):
            group, verdict = pair
            label = group.label.upper()
            preferred = next((i for i, q in enumerate(("Q4_K_M", "Q5_K_M", "IQ4_XS", "Q6_K", "Q4_K_S", "Q8_0"))
                              if label.endswith(q)), 9)
            return (SPEED_ORDER[verdict.speed], preferred, -group.total_bytes)

        group, verdict = min(runnable, key=quality)
        name = hit["repo"].lower()
        found.append({"repo": hit["repo"], "downloads": hit["downloads"], "label": group.label,
                      "bytes": group.total_bytes, "verdict": verdict, "vision": has_projector,
                      "known": name.split("/")[0] in KNOWN_PUBLISHERS,
                      "unfiltered": any(word in name for word in UNFILTERED_WORDS),
                      "link": f"{hit['repo']}:{group.label}"})
    return found


def suggestion_label(item: dict) -> str:
    tags = []
    if item["vision"]:
        tags.append("reads images")
    if item["unfiltered"]:
        tags.append("publisher-labelled uncensored")
    elif not item["known"]:
        tags.append("unknown publisher")
    return (f"{item['repo'][:50]:<50} {item['label'][:12]:<12} {human(item['bytes']):>9}  {item['verdict'].speed:<6}"
            + ("  [" + ", ".join(tags) + "]" if tags else ""))


SECTIONS = ["This machine", "Location", "Models", "Cloud keys", "Tools", "Voice", "Review"]


def ask(ui, hw: dict, options: dict, token: str | None = None) -> dict:
    """Fill ``options`` by asking. Every question has a default; Enter through all of them works."""
    ui.plan(SECTIONS)
    ui.section("This machine")
    ui.info("This machine", "\n".join(probe.summary(hw)) + "\n\nNothing is changed until you confirm the plan "
            "at the end. The installer never runs sudo.")
    ui.section("Location")
    if not options.get("root_fixed"):   # --root on the command line is not asked about again
        options["root"] = ui.text("root", "Where should it be installed?", options.get("root") or "~/coworker",
                                  detail="One folder holds everything: the agent, the engine, models, memory and "
                                         "settings.")
    ui.section("Models")

    # ---- where the model runs
    mode = ui.choose("brain", "Which models should the agent use?", [
        ("local", "Local models on this machine (private, no account needed)"),
        ("both", "Local models, plus cloud models through an API key"),
        ("cloud", "Cloud models only (no downloads, needs an API key)")], default="local")
    options["brain"] = mode

    if mode in ("local", "both"):
        buildable, reason = can_build_tandem(hw)
        if options.get("engine_binary"):
            options["tandem"] = True
        elif not buildable:
            options["tandem"] = False
            ui.info("Engine", f"The Tandem engine cannot be built here ({reason}). Hermes's own engine is used "
                              "instead. Models that need Tandem are shown as unavailable.")
        elif options.get("tandem", True):
            engine = ui.choose("engine", "Which model engine?", [
                ("tandem", "Tandem (recommended): runs models larger than the GPU by keeping their experts in RAM"),
                ("stock", "Hermes's own llama.cpp: nothing to build, best when the model fits on the GPU")],
                default="tandem",
                detail="Tandem is built here from source, which takes about ten minutes. It also runs every "
                       "model the other engine runs. Choose it unless the build tools are a problem.")
            options["tandem"] = engine == "tandem"
        rows = catalogue_rows(hw, options["tandem"])
        suggested = recommend(rows)
        picked = ui.checklist(
            "models", "Choose the local models to install.",
            [(row["model"]["id"], row_label(row), row["model"]["id"] in suggested) for row in rows if row["usable"]],
            detail="The marked ones are recommended for this machine. Speeds are estimates until a model has "
                   "been run here; sizes are downloads. You can add or remove models later.")
        options["models"] = picked
        links = list(options.get("model_links") or [])
        for text in links:
            hf.parse_link(text)   # a bad link in an answers file stops here, before anything is installed
        if not suggested and ui.interactive:
            ui.info("Models", "None of the kit's tested models runs well on this machine. "
                              "The next step looks for smaller ones on Hugging Face.")
        # Without a person to choose from the results, a search would only cost time and network.
        search = ui.interactive or "more_how" in getattr(ui, "values", {})
        if search and (not picked or ui.confirm("more_models", "Look for other models on Hugging Face?",
                                                default=not picked or not suggested)):
            ways = [("suggest", "Trending on Hugging Face, filtered to what fits this machine"),
                    ("link", "I have a Hugging Face link")]
            # llmfit may have to be fetched first. A dry run downloads and runs nothing.
            if llmfit.command() and (which("llmfit") or not options.get("dry_run")):
                ways.insert(0, ("llmfit", "llmfit: models scored for this hardware (fit, speed, quality)"))
            how = ui.choose("more_how", "How do you want to find one?", ways, default=ways[0][0])
            if how == "llmfit":
                ui.status("Asking llmfit which models suit this machine ...")
                try:
                    rows = llmfit.recommend(vision=False)
                except KitError as error:
                    rows = []
                    ui.info("llmfit", f"Could not get recommendations: {error}")
                rows.sort(key=lambda row: any(word in row["repo"].lower() for word in UNFILTERED_WORDS))
                if rows:
                    links += ui.checklist("llmfit_models", "llmfit's picks for this machine", [
                        (row["repo"], llmfit.label(row) + ("  [publisher-labelled uncensored]" if any(
                            word in row["repo"].lower() for word in UNFILTERED_WORDS) else ""), False)
                        for row in rows],
                        detail="Scored by llmfit for stock llama.cpp. The kit then picks the largest file in each "
                               "repository that fits, and checks tool calls after install.")
            if how == "suggest":
                try:
                    found = suggest_from_hf(hw, token, tandem=options["tandem"], progress=ui.status)
                except KitError as error:
                    found = []
                    ui.info("Hugging Face", f"Could not get suggestions: {error}")
                if found:
                    links += ui.checklist("hf_models", "Popular models that fit this machine", [
                        (item["link"], suggestion_label(item), False) for item in found],
                        detail="From Hugging Face's trending list, not tested by the kit. Whether a model "
                               "can call tools is checked after it is installed.")
            while how == "link" or (ui.interactive and ui.confirm("another_link", "Add a model by link?", default=False)):
                how = ""
                text = ui.text("link", "Paste a Hugging Face link (repository, file, or user/repo:QUANT):")
                if not text:
                    break
                try:
                    hf.parse_link(text)
                except KitError as error:
                    ui.info("Link", str(error))
                    continue
                links.append(text)
                if not ui.interactive:
                    break
        options["model_links"] = links
        if mode == "local" and not picked and not links:
            raise KitError(
                "no model was chosen, so the agent would have nothing to run. None of the kit's tested models "
                "fits this machine well.\n  See what would fit:   ./kit.sh models llmfit    or    ./kit.sh models "
                "suggest\n  Then install with:    ./install.sh --answers FILE  (with \"model_links\": [\"user/repo\"])\n"
                "  Or use cloud models:  choose \"Cloud models only\" and give an API key")
        options["vision"] = ui.confirm("vision", "Let models read images and screenshots?", default=True,
                                       detail="Downloads a projector of about 1 GB for each model that has one. "
                                              "Needed for desktop control.")
        window = ui.choose("context_window", "How much should a model keep in view at once (its context window)?",
                           [("auto", "Automatic: the largest that fits this machine, up to 272K tokens (recommended)"),
                            ("272000", "272K tokens: long sessions and large files; needs the most GPU memory"),
                            ("131072", "128K tokens"),
                            ("65536", "65K tokens"),
                            ("32768", "32K tokens: for small GPUs")],
                           default=str(options.get("context_window") or "auto"),
                           detail="A larger window lets the agent hold more of a conversation and more files before "
                                  "it has to summarise. Each token in the window takes GPU memory. Automatic reads "
                                  "each model's own header, works out what a token costs, and picks the largest of "
                                  "272K, 200K, 128K, 65K and 32K that fits beside the model; a fixed size is given to "
                                  "every model, up to what each was trained for, and may not load if it does not "
                                  "fit. Change it later with `kit profiles --context`.")
        options["context_window"] = None if window == "auto" else int(window)

    # ---- cloud keys
    ui.section("Cloud keys")
    keys = dict(options.get("keys") or {})
    if mode in ("cloud", "both") or ui.confirm("want_keys", "Add a cloud API key as well?", default=False,
                                               detail="Optional. Useful as a fallback, and for gated downloads."):
        chosen = ui.checklist("providers", "Which keys do you want to add?", [
            (item["id"], f"{item['name']:<44} {item['where']}", item["id"] in keys) for item in cloud.PROVIDERS],
            detail="Keys are stored in the install's .env file, readable only by you. Nothing is sent anywhere now.")
        keys = {pid: key for pid, key in keys.items() if pid in chosen}
        for pid in chosen:
            item = cloud.provider(pid)
            while True:
                key = ui.secret(f"key_{pid}", f"{item['name']} key",
                                detail=f"Create one at {item['where']}"
                                       + ("\nLeave empty to keep the key you already entered." if pid in keys else ""))
                if not key:
                    break
                problem = cloud.check_key(item, key)
                if not problem:
                    keys[pid] = key
                    break
                if not ui.interactive:
                    raise KitError(f"the {item['name']} key {problem}")
                ui.info("Key", f"That key {problem}. Try again, or leave it empty to skip.")
    options["keys"] = keys
    if mode == "cloud" and not keys:
        raise KitError("cloud-only was chosen but no key was given. Run again and add a key, or choose local models.")

    # ---- tools
    ui.section("Tools")
    sighted = bool(options.get("vision")) and (
        any((catalog.by_id(mid) or {}).get("projector") for mid in options.get("models", []))
        or bool(options.get("model_links")))
    desktop_block = ""
    if hw["display"] == "none":
        desktop_block = "no graphical session"
    elif mode != "cloud" and not sighted:
        desktop_block = "no chosen model reads images"
    parts = ui.checklist("components", "Which tools should the agent have?", [
        ("memory", "Project memory: an Obsidian-style vault the agent searches and writes", True),
        ("addons", "Workflow add-ons: Ponytail, Superpowers, Humanizer, Caveman", True),
        ("skills", "Skill packs: research, fact checking, writing, agent and skill design, product documents", True),
        ("plugins", "Extra plugins, each off until you pick it: " + ", ".join(pins()["plugin-packs"]), False),
        ("browser", "Browse the web (Playwright, in a hidden browser)", True),
        ("desktop", "Control this desktop (DeskDive: the agent moves the mouse and types)"
                    + (f"  [unavailable: {desktop_block}]" if desktop_block else ""), False),
        ("voice", "Spoken replies (Qwen3-TTS, a 4 GB download, slower than real time on a CPU)", False),
        ("listen", "Voice typing: speak instead of typing, with a microphone (recognised on this machine)", False),
        ("traces", "Trace log: record what the agent did in a local file, for debugging (never uploaded)", False),
        ("service", "Start the agent's background service at login", False)],
        detail="Desktop control: a bar appears while the agent works. Move the mouse or press a key to take "
               "control back, press Stop or Escape twice to end it. You can add any of these later with `kit add`.")
    if "desktop" in parts and desktop_block:
        ui.info("Desktop control", f"Desktop control was left out: {desktop_block}. Add it later with `kit add desktop`.")
        parts.remove("desktop")
    for name in ("memory", "addons", "skills", "plugins", "browser", "desktop", "voice", "listen", "traces",
                 "service"):
        options[name] = name in parts
    if options["plugins"]:
        options["plugin_packs"] = ui.checklist("plugin_packs", "Which extra plugins?", [
            (name, f"{name}: {pack['about']}", bool(pack.get("default")))
            for name, pack in pins()["plugin-packs"].items()],
            detail="These change how the agent works on every turn, so none is on unless you pick it. Each is "
                   "fetched from its own repository at a pinned commit. Add or remove them later with "
                   "`kit add plugins` and `kit remove plugins`.")
        options["plugins"] = bool(options["plugin_packs"])
    if options["skills"]:
        packs = pins()["skill-packs"]
        options["skill_packs"] = ui.checklist("skill_packs", "Which skill packs?", [
            (name, f"{name}: {pack['about']}", True) for name, pack in packs.items()],
            detail="Each pack is fetched from its own repository at a pinned commit and keeps its own licence. "
                   "A skill costs one line of what the agent reads at the start of a chat, and nothing more "
                   "until it is used. Add or remove them later with `kit add skills` and `kit remove skills`.")
        options["skills"] = bool(options["skill_packs"])

    # ---- voice engines
    ui.section("Voice")
    from .stages import ASR_ENGINES, TTS_ENGINES
    gib = 1 << 30
    roomy = hw.get("ram_bytes", 0) >= 24 * gib
    if options["voice"]:
        options["tts"] = ui.choose("tts", "Which voice should speak the replies?", list(TTS_ENGINES.items()),
                                   default=options.get("tts") or "qwen3-tts",
                                   detail="Speech runs on the CPU so it never competes with the chat model for the GPU."
                                          + ("" if roomy else "\nThis machine has little memory: Piper is the safer choice."))
    if options["listen"]:
        options["asr"] = ui.choose("asr", "Which model should listen?", list(ASR_ENGINES.items()),
                                   default=options.get("asr") or "nemotron",
                                   detail="All of them run locally. Nemotron is English only; pick a Whisper model for "
                                          "other languages. What you say is tidied and passed through your own word "
                                          "list (voice-dictionary.txt) before it becomes the message.")
    return options


def plan_text(hw: dict, options: dict) -> str:
    lines = [f"Install folder   {options['root']}"]
    total = 0
    for mid in options.get("models", []):
        model = catalog.by_id(mid)
        size = catalog.total_bytes(model, options.get("vision", True))
        total += size
        lines.append(f"Model            {model['name']} ({human(size)})")
    for link in options.get("model_links", []):
        lines.append(f"Model by link    {link} (sized when it is inspected)")
    if options.get("brain") != "cloud":
        lines.append("Engine           " + ("Tandem, built here from source (about 10 minutes)" if options.get("tandem")
                                            else "Hermes's own llama.cpp"))
    if options.get("brain") != "cloud":
        lines.append("Context window   " + (f"{int(options['context_window']):,} tokens for every model"
                                            if options.get("context_window")
                                            else "automatic: the largest that fits each model, up to 272K"))
    if options.get("keys"):
        lines.append("Cloud keys       " + ", ".join(sorted(options["keys"])))
    tools = [name for name in ("memory", "addons", "skills", "plugins", "browser", "desktop", "voice", "listen",
                               "traces", "service") if options.get(name)]
    if options.get("plugins"):
        lines.append("Extra plugins    " + ", ".join(options.get("plugin_packs") or []))
    if options.get("skills"):
        lines.append("Skill packs      " + ", ".join(options.get("skill_packs") or pins()["skill-packs"]))
    if options.get("voice"):
        lines.append(f"Speaks with      {options.get('tts', 'qwen3-tts')}")
    if options.get("listen"):
        lines.append(f"Listens with     {options.get('asr', 'nemotron')}")
    lines.append("Tools            " + (", ".join(tools) or "none"))
    lines.append(f"Downloads        about {human(total)} of models; {human(hw['disk_free_bytes'])} free")
    return "\n".join(lines)
