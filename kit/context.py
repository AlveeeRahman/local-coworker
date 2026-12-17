"""What every stage needs: where things go and how to run things."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .util import KIT_ROOT, KitError, Runner, pins


@dataclass
class Context:
    root: Path                       # install root. It is also HERMES_HOME.
    runner: Runner
    ui: object
    hw: dict
    options: dict = field(default_factory=dict)   # command-line options
    pins: dict = field(default_factory=pins)

    # ---- layout -----------------------------------------------------------
    @property
    def checkout(self) -> Path:
        return self.root / "hermes-agent"

    @property
    def models_dir(self) -> Path:
        return self.root / "models"

    @property
    def assets_dir(self) -> Path:
        return self.models_dir / "assets"

    @property
    def runtime_dir(self) -> Path:
        return self.root / "runtimes" / "llamacpp"

    @property
    def state_file(self) -> Path:
        return self.root / "kit-state.json"

    @property
    def kit(self) -> Path:
        return KIT_ROOT

    # ---- state ------------------------------------------------------------
    def state(self) -> dict:
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("components", {})
                data.setdefault("models", {})
                return data
            raise ValueError("not an object")
        except OSError:
            return {"components": {}, "models": {}}
        except ValueError:
            # Keep the damaged file: the next write must not erase the only record of what is installed.
            damaged = self.state_file.with_name(self.state_file.name + ".damaged")
            if not self.runner.dry_run:
                os.replace(self.state_file, damaged)
            from .util import warn
            warn(f"{self.state_file.name} could not be read and was set aside as {damaged.name}. "
                 "Run `kit adopt` to rebuild the record of what is installed.")
            return {"components": {}, "models": {}}

    def save_state(self, state: dict) -> None:
        self.runner.write(self.state_file, json.dumps(state, indent=2) + "\n")

    def mark(self, component: str, **facts) -> None:
        state = self.state()
        state.setdefault("components", {})[component] = facts or {"installed": True}
        self.save_state(state)

    # ---- hermes -----------------------------------------------------------
    @property
    def hermes_bin(self) -> Path:
        return self.checkout / ".hermes" / "bin" / "hermes"

    def env(self) -> dict:
        """Environment for everything run on Hermes's behalf. ``sudo`` is hidden from it.

        Hermes's own installer and package manager install a missing system
        library with ``sudo -n`` when sudo needs no password. This kit promises
        not to act as root, so those programs find a ``sudo`` that refuses.
        """
        mask = self.root / "cache" / "kit" / "no-sudo"
        if not self.runner.dry_run and not (mask / "sudo").exists():
            mask.mkdir(parents=True, exist_ok=True)
            (mask / "sudo").write_text("#!/bin/sh\n"
                                       'echo "sudo is hidden from the Local Coworker installer; '
                                       'run the command yourself" >&2\nexit 1\n')
            (mask / "sudo").chmod(0o755)
        return {"HERMES_HOME": str(self.root), "PATH": f"{mask}{os.pathsep}{os.environ.get('PATH', '')}"}

    def hermes(self, *args, check=True, capture=False, stdin=None, quiet=False):
        if not self.runner.dry_run and not self.hermes_bin.exists():
            raise KitError(f"Hermes is not installed at {self.checkout}. Run `kit add hermes` first.")
        return self.runner.run([self.hermes_bin, *args], env=self.env(), check=check, capture=capture,
                               stdin=stdin, quiet=quiet)

    def hermes_python(self) -> Path:
        """The Python of Hermes's own environment (it has ruamel.yaml)."""
        found = sorted((self.root / "installs").glob("*/environments/*/venv/bin/python3"))
        if not found:
            raise KitError("Hermes's Python environment was not found under "
                           f"{self.root / 'installs'}. Is Hermes installed here?")
        return found[-1]

    def merge_config(self, patch: dict) -> list[str]:
        """Apply a patch to config.yaml through Hermes's Python. Returns the changed keys."""
        config = self.root / "config.yaml"
        if self.runner.dry_run:
            self.runner.run([self.root / "installs/.../venv/bin/python3", self.kit / "kit/config_merge.py", config],
                            stdin=json.dumps(patch))
            return []
        done = self.runner.run([self.hermes_python(), "-I", self.kit / "kit/config_merge.py", config],
                               stdin=json.dumps(patch), capture=True, quiet=True)
        return [line for line in (done.stdout or "").splitlines() if line.strip()]

    def node_bin(self, name: str = "node") -> str | None:
        """Hermes ships Node; fall back to the system one."""
        found = sorted((self.root / "tools").glob(f"node-*/bin/{name}"))
        if found:
            return str(found[-1])
        from .util import which
        return which(name)

    def uv(self) -> str | None:
        """Hermes ships uv; fall back to one on PATH."""
        found = sorted((self.root / "tools").glob("uv-*/uv"))
        if found:
            return str(found[-1])
        from .util import which
        return which("uv")

    def token(self) -> str | None:
        from .cloud import read_env
        return os.environ.get("HF_TOKEN") or read_env(self.root / ".env").get("HF_TOKEN") or None
