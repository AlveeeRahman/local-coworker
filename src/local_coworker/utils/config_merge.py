"""Merge a JSON patch into Hermes's config.yaml, keeping its comments.

Run with Hermes's own Python, which ships ruamel.yaml:

    python config_merge.py /path/to/config.yaml < patch.json

The patch is ``{"set": {...nested values...}, "default": {...nested values...},
"append": {"dotted.key": [items]}, "remove": ["dotted.key", ...]}``. A key to
remove may be a list of its parts, for names that hold a dot themselves. ``set``
merges dictionaries and replaces everything else. ``default`` fills in only what
is missing, so an answer the user already gave is kept. ``append`` adds missing
items to a list and ``drop`` (same shape) takes items out of one. Prints the dotted keys
it changed, one per line, and leaves the file alone when nothing changes.
"""

import json
import os
import sys


def merge(target, patch, path, changed):
    for key, value in patch.items():
        here = f"{path}.{key}" if path else str(key)
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            merge(target[key], value, here, changed)
        elif target.get(key) != value:
            target[key] = value
            changed.append(here)


def fill(target, patch, path, changed):
    """Like merge, but a value that is already there wins."""
    for key, value in patch.items():
        here = f"{path}.{key}" if path else str(key)
        if key not in target:
            target[key] = value
            changed.append(here)
        elif isinstance(value, dict) and isinstance(target[key], dict):
            fill(target[key], value, here, changed)


def walk(target, dotted, create=False):
    parts = dotted if isinstance(dotted, list) else dotted.split(".")
    for part in parts[:-1]:
        if not isinstance(target.get(part), dict):
            if not create:
                return None, parts[-1]
            target[part] = {}
        target = target[part]
    return target, parts[-1]


def apply(data, patch):
    changed = []
    merge(data, patch.get("set") or {}, "", changed)
    fill(data, patch.get("default") or {}, "", changed)
    for dotted, items in (patch.get("append") or {}).items():
        parent, leaf = walk(data, dotted, create=True)
        current = parent.get(leaf)
        if not isinstance(current, list):
            current = parent[leaf] = []
        for item in items:
            if item not in current:
                current.append(item)
                changed.append(f"{dotted}+={item}")
    for dotted, items in (patch.get("drop") or {}).items():
        parent, leaf = walk(data, dotted)
        current = parent.get(leaf) if parent is not None else None
        if isinstance(current, list):
            for item in items:
                while item in current:
                    current.remove(item)
                    changed.append(f"{dotted}-={item}")
    for dotted in patch.get("remove") or []:
        parent, leaf = walk(data, dotted)
        if parent is not None and leaf in parent:
            del parent[leaf]
            changed.append("-" + (".".join(dotted) if isinstance(dotted, list) else dotted))
    return changed


def main():
    from ruamel.yaml import YAML

    path = sys.argv[1]
    patch = json.load(sys.stdin)
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096
    data = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            data = yaml.load(handle) or {}
    changed = apply(data, patch)
    if changed:
        tmp = path + ".tmp-download"
        mode = os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o600
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            yaml.dump(data, handle)
        os.replace(tmp, path)
    print("\n".join(changed))


if __name__ == "__main__":
    main()
