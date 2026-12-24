"""Where a released copy of the program lives, and replacing it with a newer release.

``get.sh`` unpacks a release into ``<home>/versions/<version>`` and points
``<home>/current`` at it. A copy that lives there can update itself; a source
checkout is left to git.
"""

from __future__ import annotations

import os
import re
import shutil
import tarfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .. import __version__
from ..handlers.errors import CoworkerError
from ..utils.system import PROJECT_ROOT, check_sha256, download, human, open_url, safe_text, say, which

REPO = "AlveeeRahman/local-coworker"
RELEASES = f"https://github.com/{REPO}/releases"
MAX_ARCHIVE = 64 << 20
MAX_UNPACKED = 256 << 20
_VERSION = re.compile(r"^\d+\.\d+\.\d+$")


def releases_url() -> str:
    """Where releases are downloaded from. Only https, or plain http to this machine for tests."""
    url = os.environ.get("LOCAL_COWORKER_RELEASES", RELEASES).rstrip("/")
    parts = urllib.parse.urlparse(url)
    if parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost")):
        return url
    raise CoworkerError("LOCAL_COWORKER_RELEASES must be an https:// address")


def managed_home(program: Path = PROJECT_ROOT) -> Path | None:
    """The folder ``get.sh`` keeps releases in, when this copy is one of them; None for a source checkout."""
    if program.parent.name == "versions" and not (program / ".git").exists():
        return program.parent.parent
    return None


def stable_script(program: Path = PROJECT_ROOT) -> Path:
    """The ``bin/local-coworker`` a link should point at: through ``current``, so it follows updates."""
    home = managed_home(program)
    if home and (home / "current").is_symlink() and (home / "current").resolve() == program.resolve():
        return home / "current" / "bin" / "local-coworker"
    return program / "bin" / "local-coworker"


def parse_version(text: str) -> tuple[int, int, int]:
    text = text.strip().lstrip("v")
    if not _VERSION.match(text):
        raise CoworkerError(f"{safe_text(text)!r} is not a version number")
    major, minor, patch = (int(part) for part in text.split("."))
    return major, minor, patch


def _read(url: str, limit: int = 1 << 20) -> bytes:
    try:
        if url.startswith("https://"):
            with open_url(url, timeout=30) as reply:
                return reply.read(limit + 1)[:limit]
        with urllib.request.urlopen(url, timeout=30) as reply:   # loopback only: releases_url() allows nothing else
            return reply.read(limit + 1)[:limit]
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise CoworkerError(f"could not read {url}: {error}") from error


def _save(url: str, target: Path, sha256: str) -> None:
    if url.startswith("https://"):
        download(url, target, sha256=sha256)
        return
    target.write_bytes(_read(url, MAX_ARCHIVE))
    check_sha256(target, sha256)


def latest_version() -> str:
    """The newest released version, read from the small VERSION file every release carries."""
    text = _read(f"{releases_url()}/latest/download/VERSION", 64).decode("ascii", "replace").strip()
    parse_version(text)
    return text.lstrip("v")


def unpack(archive: Path, version: str, target: Path) -> None:
    """Unpack a release archive into ``target``. It must hold one folder, ``local-coworker-<version>``,
    of plain files and folders: no links, no devices, nothing outside that folder."""
    prefix = f"local-coworker-{version}"
    total = 0
    try:
        bundle = tarfile.open(archive, "r:gz")  # noqa: SIM115 - the with below closes it
    except (OSError, tarfile.TarError) as error:
        raise CoworkerError(f"{archive.name} is not a readable archive: {error}") from error
    with bundle:
        members = bundle.getmembers()
        for member in members:
            parts = Path(member.name).parts
            if not parts or parts[0] != prefix or ".." in parts or member.name.startswith("/"):
                raise CoworkerError(f"{archive.name} holds {safe_text(member.name)!r}, outside {prefix}/. Refusing it.")
            if not (member.isfile() or member.isdir()):
                raise CoworkerError(f"{archive.name} holds {safe_text(member.name)!r}, which is not a plain file. "
                               "Refusing it.")
            total += member.size
            if total > MAX_UNPACKED:
                raise CoworkerError(f"{archive.name} unpacks to more than {human(MAX_UNPACKED)}. Refusing it.")
        for member in members:
            relative = Path(*Path(member.name).parts[1:])
            path = target / relative
            if member.isdir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with bundle.extractfile(member) as stream, open(path, "wb") as out:
                shutil.copyfileobj(stream, out)
            path.chmod(0o755 if member.mode & 0o100 else 0o644)
    if not (target / "src" / "local_coworker" / "cli.py").is_file() or not (target / "bin" / "local-coworker").is_file():
        raise CoworkerError(f"{archive.name} does not hold Local Coworker. Refusing it.")


def checksum_for(listing: str, name: str) -> str:
    """The SHA-256 a ``SHA256SUMS`` file gives for ``name``."""
    for line in listing.splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[1].lstrip("*") == name and re.fullmatch(r"[0-9a-f]{64}", fields[0]):
            return fields[0]
    raise CoworkerError(f"the release's SHA256SUMS does not list {name}")


def provenance(archive: Path) -> str:
    """Ask the GitHub CLI whether this repository's release workflow built ``archive``.
    Returns 'verified', 'failed' or 'unchecked' (no gh here, or releases are not on GitHub)."""
    import subprocess
    if not releases_url().startswith("https://github.com/") or not which("gh"):
        return "unchecked"
    try:
        done = subprocess.run(["gh", "attestation", "verify", str(archive), "--repo", REPO],
                              capture_output=True, text=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "failed"
    return "verified" if done.returncode == 0 else "failed"


def install_release(home: Path, version: str) -> Path:
    """Download release ``version``, check it, unpack it beside the others and make it current."""
    parse_version(version)
    base = f"{releases_url()}/download/v{version}"
    name = f"local-coworker-{version}.tar.gz"
    work = home / "downloads"
    work.mkdir(parents=True, exist_ok=True)
    archive = work / name
    for stale in (archive, archive.with_name(name + ".part")):
        if stale.exists() or stale.is_symlink():
            stale.unlink()
    wanted = checksum_for(_read(f"{base}/SHA256SUMS").decode("utf-8", "replace"), name)
    say(f"  downloading {name}")
    _save(f"{base}/{name}", archive, wanted)
    say("  checksum verified")
    proof = provenance(archive)
    if proof == "verified":
        say("  build provenance verified (gh attestation verify)")
    elif os.environ.get("LOCAL_COWORKER_REQUIRE_PROVENANCE") == "1":
        raise CoworkerError("build provenance could not be verified, and LOCAL_COWORKER_REQUIRE_PROVENANCE=1 is set. "
                       "Nothing was changed.")
    else:
        say("  build provenance not checked" + (" (gh could not verify it)" if proof == "failed" else
                                                " (install the GitHub CLI to check it)"))
    incoming = home / "versions" / ".incoming"
    if incoming.exists():
        shutil.rmtree(incoming)
    unpack(archive, version, incoming)
    # The new copy must start before it replaces the one that works.
    import subprocess
    try:
        shown = subprocess.run([str(incoming / "bin" / "local-coworker"), "--version"], capture_output=True, text=True, timeout=60, check=False)
        started = shown.returncode == 0 and shown.stdout.strip() == f"local-coworker {version}"
    except (OSError, subprocess.TimeoutExpired):
        started = False
    if not started:
        shutil.rmtree(incoming, ignore_errors=True)
        raise CoworkerError(f"the downloaded version {version} did not start, so the current one was kept.")
    final = home / "versions" / version
    if final.exists():
        shutil.rmtree(final)
    os.replace(incoming, final)
    switch(home, version)
    archive.unlink()
    return final


def switch(home: Path, version: str) -> None:
    """Point ``current`` at ``version`` in one step."""
    fresh = home / "current.new"
    if fresh.is_symlink() or fresh.exists():
        fresh.unlink()
    os.symlink(Path("versions") / version, fresh)
    os.replace(fresh, home / "current")


def newer(candidate: str, than: str = __version__) -> bool:
    return parse_version(candidate) > parse_version(than)
