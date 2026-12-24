"""Setup step: the document reader behind `/read`."""

from __future__ import annotations

from ...utils.system import human, say, step
from ..context import Context
from .common import fetch_file


def set_up_reader(ctx: Context) -> None:
    """GLM-OCR for `/read`. It lies outside the folder Hermes offers chat models from."""
    step("Document reader (GLM-OCR)")
    pin = ctx.pins["glm-ocr"]
    say(f"  {pin['repo']} at {pin['revision'][:10]} ({human(sum(item['bytes'] for item in pin['files']))})")
    for item in pin["files"]:
        fetch_file(ctx, pin["repo"], pin["revision"], item, ctx.models_dir / "documents" / item["path"])
    for name in ("read-document", "local_engine.py"):
        ctx.runner.copy(ctx.project / "agent" / "scripts" / name, ctx.root / "bin" / name, mode=0o755)
    ctx.mark("reader", model=pin["repo"])
