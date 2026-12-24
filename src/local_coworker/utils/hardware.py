"""Read-only scan of the machine: GPU, memory, disk, display, build tools."""

from __future__ import annotations

import os
import platform
import re
import shutil
from pathlib import Path

from .system import output, which


def _nvidia() -> list[dict]:
    text = output(["nvidia-smi", "--query-gpu=name,memory.total,memory.used,driver_version",
                   "--format=csv,noheader,nounits"])
    gpus = []
    for line in text.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) >= 4 and parts[1].isdigit():
            gpus.append({"vendor": "nvidia", "name": parts[0], "vram_mib": int(parts[1]),
                         "used_mib": int(parts[2]) if parts[2].isdigit() else 0, "driver": parts[3]})
    return gpus


def _driver_cuda() -> str:
    """The newest CUDA version the installed driver supports, from nvidia-smi's banner."""
    found = re.search(r"CUDA Version:\s*([0-9]+\.[0-9]+)", output(["nvidia-smi"]))
    return found.group(1) if found else ""


def _toolkit_cuda() -> str:
    found = re.search(r"release\s+([0-9]+\.[0-9]+)", output(["nvcc", "--version"]))
    return found.group(1) if found else ""


def _amd() -> list[dict]:
    gpus = []
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]")):
        total = card / "device/mem_info_vram_total"
        vendor = card / "device/vendor"
        try:
            if vendor.read_text().strip() == "0x1002" and total.exists():
                gpus.append({"vendor": "amd", "name": "AMD GPU",
                             "vram_mib": int(total.read_text()) // (1 << 20), "used_mib": 0, "driver": ""})
        except (OSError, ValueError):
            continue
    return gpus


def _meminfo() -> dict:
    values = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            name, _, rest = line.partition(":")
            if name in ("MemTotal", "MemAvailable"):
                values[name] = int(rest.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return values


def _physical_cores() -> int:
    seen = set()
    try:
        physical = core = None
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("physical id"):
                physical = line.split(":")[1].strip()
            elif line.startswith("core id"):
                core = line.split(":")[1].strip()
            elif not line.strip():
                if physical is not None and core is not None:
                    seen.add((physical, core))
                physical = core = None
    except OSError:
        pass
    return len(seen) or (os.cpu_count() or 1)


def _version(argv, pattern=r"([0-9]+\.[0-9]+(?:\.[0-9]+)?)") -> str:
    found = re.search(pattern, output(argv))
    return found.group(1) if found else ""


def _browsers() -> list[str]:
    """Browsers from system packages. On Ubuntu 24.04 only these can use their sandbox."""
    found = []
    for candidate in ("/opt/brave.com/brave/brave", "google-chrome", "google-chrome-stable",
                      "chromium", "chromium-browser", "microsoft-edge"):
        path = candidate if os.path.isabs(candidate) and os.access(candidate, os.X_OK) else which(candidate)
        if path and path not in found:
            found.append(path)
    return found


def _glibc() -> str:
    try:
        return platform.libc_ver()[1]
    except Exception:  # noqa: BLE001 - an unknown graphics card is an answer too
        return ""


def scan(install_root: Path | None = None) -> dict:
    """Everything the installer needs to know, as plain data."""
    gpus = _nvidia() or _amd()
    memory = _meminfo()
    target = install_root or Path.home()
    probe = target
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    disk = shutil.disk_usage(probe)
    session = os.environ.get("XDG_SESSION_TYPE", "")
    display = "wayland" if os.environ.get("WAYLAND_DISPLAY") and session != "x11" else (
        "x11" if os.environ.get("DISPLAY") else "none")
    os_release = {}
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            key, _, value = line.partition("=")
            os_release[key] = value.strip('"')
    except OSError:
        pass
    return {
        "os": platform.system(), "arch": platform.machine(),
        "distro": os_release.get("PRETTY_NAME", ""), "glibc": _glibc(),
        "gpus": gpus,
        "gpu": gpus[0] if gpus else None,
        "vram_mib": max((gpu["vram_mib"] for gpu in gpus), default=0),
        "driver_cuda": _driver_cuda() if gpus and gpus[0]["vendor"] == "nvidia" else "",
        "toolkit_cuda": _toolkit_cuda(),
        "ram_bytes": memory.get("MemTotal", 0), "ram_available_bytes": memory.get("MemAvailable", 0),
        "cores": _physical_cores(), "threads": os.cpu_count() or 1,
        "disk_free_bytes": disk.free, "disk_path": str(probe),
        "display": display,
        "tools": {
            "git": _version(["git", "--version"]), "curl": _version(["curl", "--version"]),
            "cmake": _version(["cmake", "--version"]), "nvcc": _toolkit_cuda(),
            "cargo": _version(["cargo", "--version"]), "node": _version(["node", "--version"]),
            "npm": _version(["npm", "--version"]), "uv": _version(["uv", "--version"]),
            "hf": "yes" if which("hf") else "", "wmctrl": "yes" if which("wmctrl") else "",
            "whiptail": "yes" if which("whiptail") else "", "gcc": _version(["gcc", "--version"]),
        },
        "browsers": _browsers(),
    }


def assume(hw: dict, vram_gib: float | None, ram_gib: float | None) -> dict:
    """A copy of ``hw`` describing hardware the user does not have, for planning.

    An assumed GPU is an NVIDIA one with a matching toolchain, because the point
    is to see what the installer would choose there, not whether it could be
    built on the machine running the plan.
    """
    planned = dict(hw, assumed=True)
    if vram_gib is not None:
        mib = int(vram_gib * 1024)
        gpu = {"vendor": "nvidia", "name": "assumed NVIDIA GPU", "vram_mib": mib, "used_mib": 0,
               "driver": ""} if mib > 0 else None
        planned.update(gpu=gpu, gpus=[gpu] if gpu else [], vram_mib=mib)
        if gpu:
            planned["tools"] = dict(hw["tools"], cmake=hw["tools"].get("cmake") or "assumed",
                                    nvcc=hw["tools"].get("nvcc") or "assumed", gcc=hw["tools"].get("gcc") or "assumed",
                                    git=hw["tools"].get("git") or "assumed")
            planned["toolkit_cuda"] = hw.get("toolkit_cuda") or "12.8"
    if ram_gib is not None:
        planned["ram_bytes"] = int(ram_gib * (1 << 30))
    return planned


def environment(hw: dict, version: str) -> dict:
    """What an install was made with: the versions on the machine at the time. Kept in the
    state file so a later problem can be compared against the conditions that worked."""
    import platform
    import time
    gpu = hw.get("gpu") or {}
    return {"recorded": time.strftime("%Y-%m-%d"), "version": version, "python": platform.python_version(),
            "distro": hw.get("distro", ""), "arch": hw.get("arch", ""), "glibc": hw.get("glibc", ""),
            "gpu": gpu.get("name", ""), "driver": gpu.get("driver", ""), "driver_cuda": hw.get("driver_cuda", ""),
            "toolkit_cuda": hw.get("toolkit_cuda", ""), "tools": dict(hw.get("tools") or {})}


def summary(hw: dict) -> list[str]:
    gib = 1 << 30
    lines = ["(planning for assumed hardware, not this machine)"] if hw.get("assumed") else []
    if hw["gpu"]:
        gpu = hw["gpu"]
        lines.append(f"GPU      {gpu['name']}, {gpu['vram_mib'] / 1024:.1f} GiB"
                     + (f", driver {gpu['driver']} (CUDA up to {hw['driver_cuda']})"
                        if hw["driver_cuda"] and gpu["driver"] else ""))
        if len(hw["gpus"]) > 1:
            lines.append(f"         {len(hw['gpus'])} GPUs found; Local Coworker plans for the largest one")
    else:
        lines.append("GPU      none found: models will run on the CPU, slowly")
    lines.append(f"Memory   {hw['ram_bytes'] / gib:.0f} GiB RAM, {hw['cores']} cores")
    lines.append(f"Disk     {hw['disk_free_bytes'] / 1e9:.0f} GB free at {hw['disk_path']}")
    lines.append(f"Display  {hw['display']}" + (" (desktop control can only watch on native Wayland)"
                                               if hw["display"] == "wayland" else ""))
    lines.append("System   " + ", ".join(part for part in (hw["distro"], hw["arch"],
                                                           f"glibc {hw['glibc']}" if hw["glibc"] else "") if part))
    return lines
