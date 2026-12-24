"""Small helpers shared by every setup step. Standard library only."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ..handlers.errors import CoworkerError

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG = PROJECT_ROOT / "config"
USER_AGENT = "local-coworker"


def load_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def pins() -> dict:
    return load_json(CONFIG / "versions.json")


def setting(name: str) -> str | None:
    """An environment variable of ours. Before 1.5 they began with KIT_, and those still work."""
    return os.environ.get(f"LOCAL_COWORKER_{name}") or os.environ.get(f"KIT_{name}")


def human(nbytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if nbytes < 1000 or unit == "GB":
            return f"{nbytes:.1f} {unit}" if unit != "B" else f"{int(nbytes)} B"
        nbytes /= 1000
    return f"{nbytes:.1f} GB"


_UNSAFE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def safe_text(value, limit: int = 300) -> str:
    """A string from the network or a file, made safe to print.

    Model names, repository names and file metadata are not ours. Printed raw,
    an escape sequence in one could move the cursor, recolour or retitle the
    terminal, or hide what a prompt is really asking. Control characters and
    the Unicode direction overrides are replaced, and the text is capped.
    """
    text = _UNSAFE.sub("?", str(value)).replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "\u2026"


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

    def note(self, text: str) -> None:
        """Write a line to the log without printing it."""
        if self.log is not None and not self.dry_run:
            try:
                self.log.parent.mkdir(parents=True, exist_ok=True)
                with self.log.open("a", encoding="utf-8") as handle:
                    handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
            except OSError:
                pass

    def run(self, argv, *, cwd=None, env=None, check=True, capture=False, stdin=None, quiet=False,
            timeout: float | None = None):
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
        try:
            done = subprocess.run(argv, cwd=cwd, env=full_env, input=stdin, text=True, timeout=timeout,
                                  stdout=subprocess.PIPE if capture else None,
                                  stderr=subprocess.STDOUT if capture else None, check=False)
        except FileNotFoundError as error:
            self.note(f"failed: {argv[0]} is not installed")
            raise CoworkerError(f"{argv[0]} is not installed or not on PATH") from error
        except subprocess.TimeoutExpired as error:
            self.note(f"failed: no answer in {timeout:.0f} s: {line}")
            raise CoworkerError(f"no answer in {timeout:.0f} s from: {line}") from error
        if done.returncode != 0:
            tail = (done.stdout or "")[-2000:] if capture else ""
            self.note(f"exit {done.returncode}: {line}" + (f"\n{tail}" if tail else ""))
            if check:
                raise CoworkerError(f"command failed ({done.returncode}): {line}" + (f"\n{tail}" if tail else ""))
        return done

    def write(self, path: Path, text: str, mode: int | None = None) -> None:
        self._record(("would write: " if self.dry_run else "write: ") + str(path))
        if self.dry_run:
            say(f"  would write: {path}")
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp-download")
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
            # Next to it first, then in its place: a program that is running cannot be written to.
            fresh = target.with_name(f".{target.name}.new")
            shutil.copy2(source, fresh)
            if mode is not None:
                os.chmod(fresh, mode)
            os.replace(fresh, target)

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
        done = subprocess.run([str(a) for a in argv], capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


class _SafeRedirects(urllib.request.HTTPRedirectHandler):
    """Follow redirects without leaking credentials.

    The standard handler copies every header to the new request, so a token
    meant for one host would be sent to whatever host a redirect names, and
    over plain http if the redirect asks for it. Here a redirect must stay on
    https, and the Authorization header is dropped when the host changes.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urlparse(newurl)
        if target.scheme != "https":
            raise urllib.error.HTTPError(newurl, code, "refusing a redirect that leaves https", headers, fp)
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and target.hostname != urllib.parse.urlparse(req.full_url).hostname:
            for store in (new.headers, new.unredirected_hdrs):
                store.pop("Authorization", None)
        return new


_OPENER = urllib.request.build_opener(_SafeRedirects)


# A server that is busy says so with one of these, and usually means "ask again shortly".
BUSY = (429, 500, 502, 503, 504)
RETRY_WAITS = (2, 6, 15, 30)


def _retry_after(error, default: float) -> float:
    """Seconds a busy server asked us to wait, capped so a bad header cannot stall an install."""
    try:
        asked = float((error.headers or {}).get("Retry-After", ""))
    except (TypeError, ValueError):
        return default
    return min(max(asked, 1.0), 60.0)


def open_url(url: str, *, token: str | None = None, headers: dict | None = None, timeout: float = 60):
    """Open an https URL with Local Coworker's redirect rules. The caller closes the reply.

    A busy or rate-limiting server (429, 5xx) and a dropped connection are tried
    again a few times with growing pauses; any other answer is final.
    """
    if urllib.parse.urlparse(url).scheme != "https":
        raise CoworkerError(f"refusing a non-https address: {safe_text(url)}")
    for wait in (*RETRY_WAITS, None):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            return _OPENER.open(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            if error.code not in BUSY or wait is None:
                raise
            pause = _retry_after(error, wait)
            warn(f"{urllib.parse.urlparse(url).hostname} answered HTTP {error.code}; trying again in {pause:.0f} s")
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError) as error:
            if wait is None:
                raise
            pause = wait
            warn(f"could not reach {urllib.parse.urlparse(url).hostname} ({error}); trying again in {pause:.0f} s")
        _sleep(pause)


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _http_error(url: str, error: Exception) -> CoworkerError:
    if isinstance(error, urllib.error.HTTPError):
        if error.code in (401, 403):
            return CoworkerError(f"{url} needs a Hugging Face token with access to this model "
                            "(set HF_TOKEN, and accept the model's terms on its page).")
        if error.code == 404:
            return CoworkerError(f"not found: {url}")
        return CoworkerError(f"{url} answered HTTP {error.code}")
    return CoworkerError(f"could not reach {url}: {error}")


MAX_JSON_BYTES = 32 << 20
MAX_PAGES = 50


def http_json(url: str, token: str | None = None, timeout: float = 30):
    """One JSON document. Lists that the server splits into pages are joined."""
    pages, combined = 0, None
    while url:
        pages += 1
        try:
            with open_url(url, token=token, timeout=timeout) as reply:
                raw = reply.read(MAX_JSON_BYTES + 1)
                link = reply.headers.get("Link", "")
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as error:
            raise _http_error(url, error) from error
        if len(raw) > MAX_JSON_BYTES:
            raise CoworkerError(f"{url} sent more than {MAX_JSON_BYTES >> 20} MB of JSON; refusing it")
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as error:
            raise CoworkerError(f"{url} did not answer with JSON") from error
        following = re.search(r'<([^>]+)>\s*;\s*rel="next"', link)
        if not isinstance(data, list) or (combined is None and not following):
            return data
        combined = (combined or []) + data
        url = following.group(1) if following and pages < MAX_PAGES else ""
    return combined


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check_sha256(path: Path, expected: str | None) -> None:
    """Refuse a file whose contents are not the pinned ones. It is deleted, so a rerun fetches it again."""
    if not expected:
        return
    actual = sha256_file(path)
    if actual != expected.lower():
        path.unlink()
        raise CoworkerError(f"{path.name} does not match its pinned checksum (got {actual[:16]}..., "
                       f"expected {expected[:16]}...). The file was deleted. Run the command again; "
                       "if it fails twice, do not use this model and report it.")


def download(url: str, target: Path, *, size: int | None = None, token: str | None = None,
             progress=None, chunk: int = 1 << 20, sha256: str | None = None) -> None:
    """Download with resume, then verify. A complete file of the expected size is left alone.

    Any network or disk failure becomes a CoworkerError that says to run again: the
    partial file is kept and the next run continues from it.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    for path in (target, part):
        if path.is_symlink():
            # Never write through a link someone else may have planted in the folder.
            path.unlink()
    if target.exists() and size is not None and target.stat().st_size == size:
        return
    have = part.stat().st_size if part.exists() else 0
    if size is not None and have > size:
        part.unlink()
        have = 0
    try:
        reply = open_url(url, token=token, headers={"Range": f"bytes={have}-"} if have else None)
    except urllib.error.HTTPError as error:
        if error.code == 416 and size is not None and have == size:
            check_sha256(part, sha256)
            os.replace(part, target)
            return
        raise _http_error(url, error) from error
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as error:
        raise CoworkerError(f"download failed: {url}: {error}. Run the command again to resume.") from error
    try:
        with reply:
            if have and reply.status != 206:
                have = 0  # the server ignored the range: start again
            flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | (os.O_APPEND if have else os.O_TRUNC)
            with os.fdopen(os.open(part, flags, 0o644), "ab" if have else "wb") as handle:
                done = have
                while True:
                    block = reply.read(chunk)
                    if not block:
                        break
                    done += len(block)
                    if size is not None and done > size:
                        raise CoworkerError(f"{target.name}: the server sent more than the expected {size} bytes. "
                                       "Stopped; the partial file was removed.")
                    handle.write(block)
                    if progress:
                        progress(done, size)
    except CoworkerError:
        part.unlink(missing_ok=True)
        raise
    except (http.client.HTTPException, TimeoutError, OSError) as error:
        raise CoworkerError(f"{target.name}: the download stopped ({error}). Run the command again to resume "
                       "from where it stopped.") from error
    final = part.stat().st_size
    if size is not None and final != size:
        raise CoworkerError(f"{target.name}: got {final} bytes, expected {size}. Run the command again to resume.")
    check_sha256(part, sha256)
    os.replace(part, target)
