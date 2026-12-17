"""Small helpers shared by every stage. Standard library only."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parents[1]
USER_AGENT = "local-coworker"


class KitError(Exception):
    """A failure the user can act on. The message says what to do."""


def load_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def pins() -> dict:
    return load_json(KIT_ROOT / "pins.json")


def human(nbytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if nbytes < 1000 or unit == "GB":
            return f"{nbytes:.1f} {unit}" if unit != "B" else f"{int(nbytes)} B"
        nbytes /= 1000
    return f"{nbytes:.1f} GB"


def say(text: str = "") -> None:
    print(text, flush=True)


def step(text: str) -> None:
    say(f"\n==> {text}")


def warn(text: str) -> None:
    print(f"warning: {text}", file=sys.stderr, flush=True)


class Runner:
    """Runs commands, or with ``dry_run`` prints them and changes nothing."""

    def __init__(self, dry_run: bool = False, log: Path | None = None):
        self.dry_run = dry_run
        self.log = log
        self.planned: list[str] = []

    def _record(self, line: str) -> None:
        self.planned.append(line)
        if self.log is not None:
            self.log.parent.mkdir(parents=True, exist_ok=True)
            with self.log.open("a", encoding="utf-8") as handle:
                handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")

    def run(self, argv, *, cwd=None, env=None, check=True, capture=False, stdin=None, quiet=False):
        """Run ``argv``. Returns a CompletedProcess, or None in a dry run."""
        argv = [str(part) for part in argv]
        line = " ".join(shlex.quote(part) for part in argv) + (f"   (in {cwd})" if cwd else "")
        self._record(("would run: " if self.dry_run else "run: ") + line)
        if self.dry_run:
            say(f"  would run: {line}")
            return None
        if not quiet:
            say(f"  $ {line}")
        full_env = dict(os.environ, **(env or {}))
        done = subprocess.run(argv, cwd=cwd, env=full_env, input=stdin, text=True,
                              stdout=subprocess.PIPE if capture else None,
                              stderr=subprocess.STDOUT if capture else None)
        if check and done.returncode != 0:
            detail = f"\n{done.stdout[-2000:]}" if capture and done.stdout else ""
            raise KitError(f"command failed ({done.returncode}): {line}{detail}")
        return done

    def write(self, path: Path, text: str, mode: int | None = None) -> None:
        self._record(("would write: " if self.dry_run else "write: ") + str(path))
        if self.dry_run:
            say(f"  would write: {path}")
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".kit-tmp")
        tmp.write_text(text, encoding="utf-8")
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)

    def copy(self, source: Path, target: Path, mode: int | None = None) -> None:
        self._record(("would copy: " if self.dry_run else "copy: ") + f"{source} -> {target}")
        if self.dry_run:
            say(f"  would copy: {source} -> {target}")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(source, target)
            if mode is not None:
                os.chmod(target, mode)

    def link(self, source: Path, target: Path) -> None:
        self._record(("would link: " if self.dry_run else "link: ") + f"{target} -> {source}")
        if self.dry_run:
            say(f"  would link: {target} -> {source}")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink() or target.exists():
            if target.is_symlink() and os.readlink(target) == str(source):
                return
            target.unlink()
        target.symlink_to(source)

    def mkdir(self, path: Path) -> None:
        if self.dry_run:
            self._record(f"would create: {path}")
            return
        path.mkdir(parents=True, exist_ok=True)


def which(name: str) -> str | None:
    return shutil.which(name)


def output(argv, timeout: float = 20) -> str:
    """Output of a read-only probe command, or '' when it is missing or fails."""
    try:
        done = subprocess.run([str(a) for a in argv], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def http_json(url: str, token: str | None = None, timeout: float = 30):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return json.loads(reply.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise KitError(f"{url} needs a Hugging Face token with access to this model "
                           "(set HF_TOKEN, and accept the model's terms on its page).") from error
        if error.code == 404:
            raise KitError(f"not found: {url}") from error
        raise KitError(f"{url} answered HTTP {error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise KitError(f"could not reach {url}: {error}") from error


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url: str, target: Path, *, size: int | None = None, token: str | None = None,
             progress=None, chunk: int = 1 << 20) -> None:
    """Download with resume. A complete file of the expected size is left alone."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and size is not None and target.stat().st_size == size:
        return
    part = target.with_name(target.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    if size is not None and have > size:
        part.unlink()
        have = 0
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    if have:
        request.add_header("Range", f"bytes={have}-")
    try:
        reply = urllib.request.urlopen(request, timeout=60)
    except urllib.error.HTTPError as error:
        if error.code == 416 and size is not None and have == size:
            os.replace(part, target)
            return
        if error.code in (401, 403):
            raise KitError(f"{url} needs a Hugging Face token with access to this model.") from error
        raise KitError(f"download failed with HTTP {error.code}: {url}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise KitError(f"download failed: {url}: {error}") from error
    with reply:
        if have and reply.status != 206:
            have = 0  # the server ignored the range: start again
        mode = "ab" if have else "wb"
        with open(part, mode) as handle:
            done = have
            while True:
                block = reply.read(chunk)
                if not block:
                    break
                handle.write(block)
                done += len(block)
                if progress:
                    progress(done, size)
    final = part.stat().st_size
    if size is not None and final != size:
        raise KitError(f"{target.name}: got {final} bytes, expected {size}. Run the command again to resume.")
    os.replace(part, target)
