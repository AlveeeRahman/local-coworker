"""Will a model run on this machine, and how well.

Before a file is downloaded only its size is known, so this is a coarse
verdict in four bands, the same idea Hermes uses in its own model browser.
Once a model is on disk, Hermes prices it exactly from the GGUF header and
Local Coworker's calibration measures it. An estimate chooses what to try. Only a
measurement is recorded as a model's window.
"""

from __future__ import annotations

from dataclasses import dataclass

GIB = 1 << 30
# A 64K context cache plus runtime buffers: a fixed part, and a part that grows
# with the model, because wider and deeper models keep more per token. On the
# test host this puts a 27B dense model at 65K just past a 20 GiB card, which is
# what was measured.
KV_AND_OVERHEAD = 4 * GIB
KV_SHARE_OF_WEIGHTS = 0.10
PROJECTOR = 1 * GIB
VRAM_HEADROOM = 0.97
RAM_SHARE = 0.80          # of total RAM a model may take; the rest stays with the desktop
DISK_MARGIN = 10 * 10**9  # never fill the disk to the last gigabyte

GPU, SPLIT, DISK, NO = "gpu", "split", "disk", "no"
ORDER = {GPU: 0, SPLIT: 1, DISK: 2, NO: 3}
# Tokens per second to assume for a model nobody measured, by where it runs.
USUAL_SPEED = {GPU: 30, SPLIT: 12, DISK: 3}
TEXT = {
    GPU: "fits on the GPU",
    SPLIT: "runs with part on the CPU",
    DISK: "larger than memory: read from disk",
    NO: "does not fit",
}


@dataclass
class Verdict:
    band: str
    reason: str
    speed: str            # fast | medium | slow | very slow | -
    needs_tandem: bool = False

    @property
    def text(self) -> str:
        return TEXT[self.band]

    @property
    def runs(self) -> bool:
        return self.band != NO


def judge(total_bytes: int, hw: dict, *, moe: bool | None = None, projector: bool = False,
          tandem: bool = True) -> Verdict:
    """Coarse verdict for a model of ``total_bytes`` on hardware ``hw`` (from probe.scan).

    ``moe`` is True for a mixture-of-experts model, False for a dense one and
    None when unknown. ``tandem`` says whether the Tandem engine will be built:
    without it a model larger than memory cannot be read from disk.
    """
    vram = int(hw.get("vram_mib", 0)) * (1 << 20)
    ram = int(hw.get("ram_bytes", 0))
    extra = KV_AND_OVERHEAD + int(total_bytes * KV_SHARE_OF_WEIGHTS) + (PROJECTOR if projector else 0)
    need = total_bytes + extra
    if vram and need <= vram * VRAM_HEADROOM:
        return Verdict(GPU, f"needs about {need / GIB:.0f} GiB of {vram / GIB:.0f} GiB VRAM", "fast")
    if need <= vram + ram * RAM_SHARE:
        if not vram:
            return Verdict(SPLIT, "no GPU: runs on the CPU", "slow")
        if moe:
            return Verdict(SPLIT, "experts stay in RAM, the GPU caches the busiest ones",
                           "fast" if tandem else "medium", needs_tandem=tandem)
        share = max(0.0, min(1.0, (vram * VRAM_HEADROOM - extra) / max(total_bytes, 1)))
        speed = "medium" if share >= 0.75 else "slow"
        return Verdict(SPLIT, f"about {share * 100:.0f}% of the weights fit on the GPU, the rest runs on the CPU",
                       speed)
    if moe and tandem and vram:
        return Verdict(DISK, f"{total_bytes / GIB:.0f} GiB of weights against {ram / GIB:.0f} GiB RAM: "
                       "usable only while its prompt cache is warm", "very slow", needs_tandem=True)
    return Verdict(NO, f"needs about {need / GIB:.0f} GiB; this machine has {vram / GIB:.0f} GiB VRAM "
                   f"and {ram / GIB:.0f} GiB RAM", "-")


def fits_disk(total_bytes: int, hw: dict, already: int = 0) -> bool:
    return total_bytes + already + DISK_MARGIN <= int(hw.get("disk_free_bytes", 0))


def best_group(groups, hw: dict, *, moe: bool | None = None, projector: bool = False, tandem: bool = True):
    """The largest quantisation with the best band. Returns (group, verdict) or (None, None)."""
    scored = []
    for group in groups:
        verdict = judge(group.total_bytes, hw, moe=moe, projector=projector, tandem=tandem)
        if verdict.runs and fits_disk(group.total_bytes, hw):
            scored.append((ORDER[verdict.band], -group.total_bytes, group, verdict))
    if not scored:
        return None, None
    scored.sort(key=lambda row: (row[0], row[1]))
    _, _, group, verdict = scored[0]
    return group, verdict


def assign_roles(choices: list[dict]) -> dict:
    """Pick which chosen model does what. ``choices``: dicts with id, verdict, vision, bytes,
    roles (catalogue hints, may be empty) and optional decode_tok_s.

    default  : a measured or predicted speed, or what is usual for its band; then size
    eyes     : fastest model that reads images
    worker   : smallest model, for parallel delegated tasks
    """
    usable = [item for item in choices if item["verdict"].runs]
    if not usable:
        return {}

    def pace(item):
        band = item["verdict"].band
        return (-(item.get("decode_tok_s") or USUAL_SPEED.get(band, 5)), ORDER[band], -item["bytes"])

    parents = [item for item in usable if "worker" not in (item.get("roles") or []) or len(usable) == 1]
    roles = {"default": min(parents or usable, key=pace)["id"]}
    sighted = [item for item in usable if item.get("vision")]
    if sighted:
        roles["eyes"] = min(sighted, key=pace)["id"]
    workers = [item for item in usable if "worker" in (item.get("roles") or [])]
    if workers:
        roles["worker"] = min(workers, key=lambda item: item["bytes"])["id"]
    elif len(usable) > 1:
        smallest = min(usable, key=lambda item: item["bytes"])
        if smallest["id"] != roles["default"] and smallest["verdict"].band == GPU:
            roles["worker"] = smallest["id"]
    return roles
