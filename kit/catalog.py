"""The kit's own model catalogue: models that were run on the test host."""

from __future__ import annotations

from .util import KIT_ROOT, load_json


def skill_map() -> dict:
    return load_json(KIT_ROOT / "catalog" / "skill-map.json")


def models() -> list[dict]:
    return load_json(KIT_ROOT / "catalog" / "models.json")["models"]


def by_id(model_id: str) -> dict | None:
    for model in models():
        if model["id"] == model_id:
            return model
    return None


def total_bytes(model: dict, with_projector: bool = True) -> int:
    total = sum(item["bytes"] for item in model["files"])
    if with_projector and model.get("projector"):
        total += model["projector"]["bytes"]
    return total
