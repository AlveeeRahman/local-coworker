"""Run one local model for a short job, beside the server Hermes keeps running.

Used by ``read-document`` (reading PDFs and pictures) and by ``local-coworker doctor --models``. Standard
library only. Both need the graphics card for a moment, so the model Hermes has loaded is put away
first and comes back by itself with the next message. A model that is answering is never put away.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


class EngineError(Exception):
    """Something the user can act on."""


def _request(url: str, body: dict | None = None, *, key: str = "", timeout: float = 30) -> dict:
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(body).encode() if body is not None else None
    # Always this machine: a proxy from the environment must not see the request.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(urllib.request.Request(url, data=data, headers=headers), timeout=timeout) as reply:
        return json.loads(reply.read() or b"{}")


class Router:
    """The llama-server Hermes runs, or nothing when it is not running."""

    def __init__(self, home: Path):
        self.base = self.key = self.engine = ""
        folder = Path(home) / "runtimes" / "llamacpp"
        with contextlib.suppress(OSError, ValueError):
            state = json.loads((folder / "server.json").read_text(encoding="utf-8"))
            self.engine = str(state.get("executable") or "")
            base = str(state.get("base_url") or "").removesuffix("/v1")
            if urllib.parse.urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1"):
                self.base = base
            self.key = (folder / ".api_key").read_text(encoding="utf-8").strip()

    def loaded(self) -> list[str]:
        if not self.base:
            return []
        try:
            models = _request(f"{self.base}/models", key=self.key, timeout=5).get("data") or []
        except (OSError, ValueError):
            return []
        return [model["id"] for model in models
                if (model.get("status") or {}).get("value") not in (None, "unloaded", "failed")]

    def busy(self) -> bool:
        """True when a loaded model is answering, or cannot say that it is not."""
        for model in self.loaded():
            try:
                slots = _request(f"{self.base}/slots?model={urllib.parse.quote(model)}&autoload=false",
                                 key=self.key, timeout=10)
            except (OSError, ValueError):
                return True
            if any(slot.get("is_processing") for slot in slots):
                return True
        return False

    def put_away(self, timeout: float = 60) -> list[str]:
        """Take the loaded models out of the graphics card. Returns their names."""
        names = self.loaded()
        for name in names:
            with contextlib.suppress(OSError, ValueError):
                _request(f"{self.base}/models/unload", {"model": name}, key=self.key, timeout=timeout)
        end = time.monotonic() + timeout
        while names and self.loaded():
            if time.monotonic() > end:
                raise EngineError("the loaded model did not leave the graphics card in time")
            time.sleep(0.3)
        return names


def free_vram_mib() -> int | None:
    """Free memory of the first NVIDIA card, or None without one."""
    try:
        done = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                              capture_output=True, text=True, timeout=15, check=False)
        return int(done.stdout.splitlines()[0]) if done.returncode == 0 else None
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


class Server:
    """``with Server(engine, args) as server: server.chat({...})``. Stops with the block.

    With ``preset`` the model is started from a section of a preset file, the way Hermes starts it,
    so every option is read by the engine's own parser. ``env`` adds the engine's environment.
    """

    def __init__(self, engine: str | Path, args: list[str] | None = None, *, preset: dict | None = None,
                 env: dict | None = None, start_timeout: float = 300):
        self.engine, self.args, self.start_timeout = str(engine), list(args or []), start_timeout
        self.env = dict(os.environ, **(env or {}))
        self.preset: tempfile._TemporaryFileWrapper | None = None
        if preset is not None:
            self.preset = tempfile.NamedTemporaryFile("w", prefix="local-engine-", suffix=".ini", encoding="utf-8")  # noqa: SIM115 - __exit__ closes it
            self.preset.write(f"[{self.NAME}]\n" + "".join(f"{key} = {value}\n" for key, value in preset.items()))
            self.preset.flush()
            self.args += ["--models-preset", self.preset.name, "--models-max", "1"]
        self.log = tempfile.NamedTemporaryFile("w+", prefix="local-engine-", suffix=".log", errors="replace")  # noqa: SIM115 - __exit__ closes it
        self.process: subprocess.Popen | None = None
        self.base = ""

    NAME = "model-under-test"

    def _ready(self) -> bool:
        if self.preset is None:
            return True
        for model in _request(f"{self.base}/models", timeout=5).get("data") or []:
            if model["id"] == self.NAME:
                status = model.get("status") or {}
                if status.get("value") == "unloaded" and not self.asked:
                    self.asked = True
                    _request(f"{self.base}/models/load", {"model": self.NAME}, timeout=30)
                elif status.get("value") == "failed" or status.get("failed") or (
                        self.asked and status.get("value") == "unloaded"):
                    raise EngineError(self.why())
                return status.get("value") == "loaded"
        raise EngineError("the engine did not accept the model's settings")

    def __enter__(self) -> Server:
        self.asked = False
        # A plain kill must still stop the model: SystemExit runs the clean-up below.
        with contextlib.suppress(ValueError):          # only the main thread may set this
            if signal.getsignal(signal.SIGTERM) == signal.SIG_DFL:
                signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.base = f"http://127.0.0.1:{port}"
        argv = [self.engine, "--host", "127.0.0.1", "--port", str(port), "--no-webui", *self.args]
        try:
            self.process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=self.log, stderr=subprocess.STDOUT,
                                            env=self.env)
        except OSError as error:
            raise EngineError(f"the model engine did not start: {error}") from None
        end = time.monotonic() + self.start_timeout
        try:
            while True:
                if self.process.poll() is not None:
                    raise EngineError(self.why())
                with contextlib.suppress(OSError, ValueError):
                    _request(f"{self.base}/health", timeout=3)
                    if self._ready():
                        return self
                if time.monotonic() > end:
                    raise EngineError(f"the model was not ready after {self.start_timeout:.0f} s")
                time.sleep(0.3)
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_exc) -> None:
        if self.process and self.process.poll() is None:
            self.process.send_signal(signal.SIGTERM)
            try:
                self.process.wait(20)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(10)

    def why(self) -> str:
        """The line of the log that says what went wrong."""
        with contextlib.suppress(OSError, ValueError):
            text = Path(self.log.name).read_text(encoding="utf-8", errors="replace")
            if re.search(r"out of memory|unable to allocate|failed to allocate", text, re.IGNORECASE):
                return "out of memory"
            lines = [line.strip() for line in text.splitlines() if re.search(r"error|failed|unknown", line, re.IGNORECASE)]
            if lines:
                return lines[0][-200:]
        return "the engine stopped without saying why"

    def get(self, route: str, timeout: float = 30) -> dict:
        return self._ask(route + (f"?model={self.NAME}" if self.preset else ""), None, timeout)

    def chat(self, body: dict, timeout: float = 900) -> dict:
        return self._ask("/v1/chat/completions", dict(body, model=self.NAME) if self.preset else body, timeout)

    def _ask(self, route: str, body: dict | None, timeout: float) -> dict:
        try:
            return _request(f"{self.base}{route}", body, timeout=timeout)
        except urllib.error.HTTPError as error:
            with contextlib.suppress(Exception):
                raise EngineError(str(json.loads(error.read())["error"]["message"])[:300]) from None
            raise EngineError(f"the engine answered with error {error.code}") from None
        except TimeoutError:
            raise EngineError(f"no answer after {timeout:.0f} s") from None
        except (OSError, ValueError):
            if self.process and self.process.poll() is not None:
                raise EngineError(self.why()) from None
            raise EngineError("the engine stopped answering") from None


def install_home() -> Path:
    given = os.environ.get("HERMES_HOME")
    return Path(given) if given else Path(__file__).resolve().parents[1]
