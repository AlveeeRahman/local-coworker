"""Files that Local Coworker's patches add to Hermes, for tests that run without a Hermes checkout."""

import importlib.util
import tempfile
from pathlib import Path

PATCHES = Path(__file__).resolve().parent.parent / "patches" / "hermes-agent"


def text(name: str) -> str:
    """The whole of a file that one of the patches creates."""
    for patch in sorted(PATCHES.glob("*.patch")):
        lines = iter(patch.read_text(encoding="utf-8").split("\n"))
        if any(line == "--- /dev/null" and next(lines, "") == f"+++ b/{name}" for line in lines):
            next(lines)                                     # @@ -0,0 +1,N @@
            kept = []
            for line in lines:
                if not line.startswith("+"):
                    break
                kept.append(line[1:])
            return "\n".join(kept) + "\n"
    raise FileNotFoundError(name)


def skill_register():
    """A fresh copy of the module that knows which skills are in use."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "skill_register.py"
        path.write_text(text("agent/skill_register.py"), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("skill_register", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module
