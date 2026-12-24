"""Recommendations from llmfit, a hardware-fit scorer for local models.

llmfit (https://github.com/AlexsJones/llmfit, MIT) keeps a database of models
and scores each one for this machine: fit, estimated speed, quality. Local Coworker
uses it as a second source of suggestions beside its own tested catalogue. It
is run through ``uvx`` when it is not installed, which fetches it from PyPI.

llmfit knows stock llama.cpp. It does not know the Tandem engine, so a large
mixture-of-experts model can run better here than llmfit predicts.
"""

from __future__ import annotations

import json
import re
import subprocess

from ..handlers.errors import CoworkerError
from ..utils.system import safe_text, which

FIT_TEXT = {"perfect": "fits with room to spare", "good": "fits", "marginal": "tight fit", "too_tight": "does not fit"}
USE_CASES = ("general", "coding", "reasoning", "chat", "multimodal")


def command() -> list[str] | None:
    """An installed llmfit, else a pinned release run through uvx. Never an unpinned fetch."""
    if which("llmfit"):
        return ["llmfit"]
    if which("uvx"):
        from ..utils.system import pins
        return ["uvx", pins()["llmfit"]["pypi"]]
    return None


def recommend(*, limit: int = 12, use_case: str = "", vision: bool = False, scan: int = 120,
              timeout: float = 240) -> list[dict]:
    """llmfit's best tool-capable GGUF models for this machine, one per repository.

    Only entries that name a GGUF repository are kept: Local Coworker runs GGUF files.
    """
    base = command()
    if base is None:
        raise CoworkerError("llmfit is not installed and uvx is not available to fetch it. "
                       "Install uv (https://docs.astral.sh/uv/) or run: pip install llmfit")
    # Only options that every llmfit 1.1 release accepts. Older ones have no --codes,
    # so the display strings are normalised in pick() instead.
    argv = [*base, "recommend", "--json", "--limit", str(scan), "--min-fit", "good",
            "--capability", "vision,tool_use" if vision else "tool_use"]
    if use_case:
        argv += ["--use-case", use_case]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CoworkerError(f"llmfit did not answer: {error}") from error
    if done.returncode != 0:
        raise CoworkerError("llmfit failed: " + (done.stderr.strip() or done.stdout.strip())[-300:])
    try:
        data = json.loads(done.stdout)
    except ValueError as error:
        raise CoworkerError("llmfit printed something that is not JSON") from error
    return pick(data, limit)


def _code(value) -> str:
    """'Tool Use' and 'tool_use' both become 'tool_use'."""
    return str(value or "").strip().lower().replace(" ", "_").replace("-", "_")


def pick(data: dict, limit: int = 12) -> list[dict]:
    """Reduce llmfit's list to GGUF repositories, best score first, one row each."""
    rows, seen = [], set()
    for model in data.get("models") or []:
        if not model.get("runnable", True):
            continue
        sources = model.get("gguf_sources") or []
        name = str(model.get("name") or "")
        repo = sources[0].get("repo") if sources and isinstance(sources[0], dict) else (
            name if name.lower().endswith("-gguf") else "")
        if not repo or repo in seen:
            continue
        seen.add(repo)
        caps = [_code(cap) for cap in (model.get("capability_ids") or model.get("capabilities") or [])]
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            continue   # not a repository name: llmfit's data is not ours to trust
        rows.append({
            "repo": repo, "base": safe_text(name, 120), "params": safe_text(model.get("parameter_count") or "", 12),
            "quant": safe_text(model.get("best_quant") or "", 16), "fit": _code(model.get("fit_level")),
            "mode": _code(model.get("run_mode")), "tps": model.get("estimated_tps"),
            "context": model.get("usable_context") or model.get("context_length"),
            "moe": bool(model.get("is_moe")), "vision": "vision" in caps,
            "license": safe_text(model.get("license") or "", 40), "score": model.get("score") or 0,
            "disk_gb": model.get("disk_size_gb")})
    def score(row) -> float:
        try:
            return float(row["score"])
        except (TypeError, ValueError):
            return 0.0

    rows.sort(key=lambda row: -score(row))
    return rows[:limit]


def label(row: dict) -> str:
    speed = f"{row['tps']:.0f} tok/s est." if isinstance(row["tps"], (int, float)) and not isinstance(
        row["tps"], bool) else ""
    tags = [tag for tag in ("reads images" if row["vision"] else "", row["license"]) if tag]
    return (f"{row['repo'][:50]:<50} {row['params']:>6} {row['quant'][:8]:<8} "
            f"{FIT_TEXT.get(row['fit'], row['fit']):<24} {speed:<14}" + ("[" + ", ".join(tags) + "]" if tags else ""))
