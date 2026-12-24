"""Setup step: the engine that runs local models."""

from __future__ import annotations

import re
from pathlib import Path

from ...handlers.errors import CoworkerError
from ...utils.system import output, say, step, which
from .. import dependencies
from ..context import Context
from .common import patched_checkout


def _has_library(name: str) -> bool:
    """True when the dynamic linker knows ``name``, or when that cannot be asked (no ldconfig)."""
    for tool in ("ldconfig", "/sbin/ldconfig", "/usr/sbin/ldconfig"):
        listing = output([tool, "-p"]) if (which(tool) or Path(tool).exists()) else None
        if listing:
            return name in listing
    return True


def engine_version(binary: Path) -> tuple[str, str]:
    text = output([binary, "--version"]) or ""
    if not text:
        # llama-server prints its version on stderr.
        import subprocess
        try:
            done = subprocess.run([str(binary), "--version"], capture_output=True, text=True, timeout=30, check=False)
            text = done.stdout + done.stderr
        except (OSError, subprocess.TimeoutExpired):
            text = ""
    found = re.search(r"build (\d+), commit ([0-9a-f]+)", text)
    return (f"b{found.group(1)}", found.group(2)) if found else ("", "")


def set_up_engine(ctx: Context) -> None:
    step("Model engine (Tandem)")
    pin = ctx.pins["tandem.cpp"]
    given = ctx.options.get("engine_binary")
    hw = ctx.hw
    has_gpu = bool(hw.get("gpu") and hw["gpu"]["vendor"] == "nvidia")
    arch = ctx.options.get("cuda_arch")
    if given:
        binary = Path(given).expanduser().resolve()
        if not ctx.runner.dry_run and not binary.is_file():
            raise CoworkerError(f"--engine-binary {binary} does not exist")
        say(f"  using the engine at {binary}")
    else:
        # --cuda-arch names the GPU generation to compile for, so the engine can be built on a
        # machine whose GPU is absent or different (a build server, CI). It is then built and
        # checked but not put into use here: without a GPU it cannot start.
        if arch and not re.fullmatch(r"\d{2,3}(;\d{2,3})*", str(arch)):
            raise CoworkerError("--cuda-arch takes CUDA compute capabilities without the dot, such as 89, or 75;86;89")
        if not has_gpu and not arch:
            say("  no NVIDIA GPU: keeping Hermes's own engine. Models that need Tandem are not offered.")
            ctx.mark("engine", kind="stock")
            return
        lacking = [need for need in dependencies.missing(["engine"]) if has_gpu or need.get("command") != "nvidia-smi"]
        if lacking and not ctx.runner.dry_run:
            raise CoworkerError("building the Tandem engine needs:\n" + dependencies.advice(lacking) + "\n"
                           "  Or run with --no-tandem to keep Hermes's own engine.")
        source = ctx.root / "engine" / "tandem.cpp"
        build = ctx.root / "engine" / "build"
        binary = build / "bin" / "llama-server"
        cached = ctx.options.get("tandem_source")
        names = list(pin["patches"])
        toolkit = hw.get("toolkit_cuda") or "0"
        if float(toolkit.split(".")[0] or 0) < 13:
            names = list(pin["patches_cuda_before_13"]) + names
        patched_checkout(ctx, pin["repo"], pin["commit"], source, ctx.project / "patches" / "tandem.cpp", names,
                         Path(cached) if cached else None)
        if binary.exists() and engine_version(binary)[0] == pin["engine_tag"] and not ctx.options.get("rebuild"):
            say(f"  engine already built: {binary}")
        else:
            ctx.runner.run(["cmake", "-S", source, "-B", build, *pin["cmake"],
                            f"-DCMAKE_CUDA_ARCHITECTURES={arch or 'native'}"])
            ctx.runner.run(["cmake", "--build", build, "--target", "llama-server", "-j", str(hw["cores"])])
    if not given and arch and not has_gpu and not ctx.runner.dry_run:
        if not binary.is_file():
            raise CoworkerError(f"the build finished without producing {binary}")
        say(f"  built {binary} for CUDA architecture {arch} (CUDA toolkit {hw.get('toolkit_cuda') or 'unknown'}).\n"
            "  It was not started or put into use: this machine has no NVIDIA GPU to run it on.")
        return
    tag, commit = (pin["engine_tag"], pin["commit"][:9]) if ctx.runner.dry_run else engine_version(binary)
    if not tag:
        raise CoworkerError(f"{binary} did not report a build number. It is not a usable llama-server.")
    ctx.merge_config({"set": {"local_runtime": {"enabled": True, "engine_binary": str(binary),
                                                "engine_backend": "cuda", "engine_tag": tag}}})
    ctx.mark("engine", kind="tandem", binary=str(binary), tag=tag, commit=commit)


def engine_facts(ctx: Context) -> dict | None:
    fact = ctx.state().get("components", {}).get("engine") or {}
    if fact.get("kind") == "tandem":
        return {"name": "tandem.cpp", "tag": fact.get("tag", ""), "commit": fact.get("commit", "")}
    return None
