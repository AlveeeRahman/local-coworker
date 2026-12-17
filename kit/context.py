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
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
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
        return {"HERMES_HOME": str(self.root)}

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

    def token(self) -> str | None:
        from .cloud import read_env
        return os.environ.get("HF_TOKEN") or read_env(self.root / ".env").get("HF_TOKEN") or None
