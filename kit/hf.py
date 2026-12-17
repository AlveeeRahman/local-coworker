"""Hugging Face: turn a pasted link into files, list a repository, search for GGUF models."""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass, field

from .util import KitError, http_json

HF = "https://huggingface.co"
_HOSTS = ("huggingface.co", "www.huggingface.co", "hf.co")
_QUANT = re.compile(
    r"(?i)(?:^|[-._/])((?:UD-)?(?:I?Q[0-9]+(?:_[0-9A-Z]+)*|F16|F32|BF16|FP16|FP8)(?:[-_](?:XL|XXS|XS|S|M|L))?)(?=[-._/]|$)")
_SHARD = re.compile(r"^(?P<stem>.+)-(?P<index>\d{5})-of-(?P<count>\d{5})\.gguf$")
# Preference when the user names no quantisation: quality first among sizes that fit.
QUANT_RANK = ["Q8_0", "Q6_K", "Q5_K_M", "Q5_K_S", "Q4_K_M", "IQ4_XS", "Q4_K_S", "Q4_0", "Q3_K_M", "IQ3_M",
              "IQ3_XXS", "Q3_K_S", "Q2_K"]


@dataclass
class Link:
    repo: str
    revision: str = "main"
    path: str = ""        # a file, or a folder inside the repo, or ''
    quant: str = ""       # from an Ollama-style tag: hf.co/user/repo:Q4_K_M


@dataclass
class FileGroup:
    """One runnable model: a single .gguf or every shard of a split one."""
    label: str                     # quantisation, e.g. Q4_K_M
    files: list = field(default_factory=list)   # [{"path":..., "bytes":...}] in load order
    model_id: str = ""             # file stem Hermes will show in /model

    @property
    def total_bytes(self) -> int:
        return sum(item["bytes"] for item in self.files)


def parse_link(text: str) -> Link:
    """Accept what people actually paste.

    - ``user/repo`` and ``user/repo:Q4_K_M``
    - ``https://huggingface.co/user/repo`` (also ``/tree/<rev>/<folder>``)
    - ``.../blob/<rev>/<file>`` and ``.../resolve/<rev>/<file>``
    - ``hf.co/user/repo:Q4_K_M``
    An address that is not a model repository is refused, never guessed at.
    """
    raw = text.strip().strip("\"'")
    if not raw:
        raise KitError("empty link")
    raw = raw.split("?")[0].split("#")[0]
    if "://" in raw or raw.split("/")[0].lower() in _HOSTS:
        parsed = urllib.parse.urlparse(raw if "://" in raw else "https://" + raw)
        if parsed.netloc.lower() not in _HOSTS:
            raise KitError(f"{parsed.netloc} is not Hugging Face. Paste a huggingface.co model link.")
        parts = [urllib.parse.unquote(part) for part in parsed.path.split("/") if part]
    else:
        parts = [part for part in raw.split("/") if part]
    if parts and parts[0] in ("datasets", "spaces"):
        raise KitError("that link is a dataset or a Space, not a model")
    if len(parts) < 2:
        raise KitError(f"'{text.strip()}' is not a model link. Expected user/repo or a huggingface.co URL.")
    owner, name = parts[0], parts[1]
    quant = ""
    if ":" in name:
        name, quant = name.split(":", 1)
    if not re.fullmatch(r"[\w.-]+", owner) or not re.fullmatch(r"[\w.-]+", name):
        raise KitError(f"'{owner}/{name}' is not a valid repository name")
    link = Link(repo=f"{owner}/{name}", quant=quant.upper())
    rest = parts[2:]
    if rest:
        if rest[0] not in ("blob", "resolve", "tree") or len(rest) < 2:
            raise KitError(f"cannot tell which file '{text.strip()}' means. "
                           "Paste the repository link, or the link of one .gguf file.")
        link.revision = rest[1]
        link.path = "/".join(rest[2:])
    return link


def quant_of(path: str) -> str:
    found = _QUANT.findall(path.rsplit("/", 1)[-1]) or _QUANT.findall(path)
    return found[-1].upper() if found else ""


def repo_tree(repo: str, revision: str = "main", token: str | None = None) -> list[dict]:
    """Every file in the repository with its size."""
    url = f"{HF}/api/models/{repo}/tree/{urllib.parse.quote(revision, safe='')}?recursive=true"
    listing = http_json(url, token)
    if not isinstance(listing, list):
        raise KitError(f"unexpected answer listing {repo}")
    return [{"path": item["path"], "bytes": int(item.get("size") or 0),
             "sha256": (item.get("lfs") or {}).get("oid", "")}
            for item in listing if item.get("type") == "file"]


def is_projector(path: str) -> bool:
    return path.rsplit("/", 1)[-1].lower().startswith("mmproj")


def is_extra(path: str) -> bool:
    """Companion files that are not a chat model: projectors, draft heads, encoders."""
    name = path.rsplit("/", 1)[-1].lower()
    return name.startswith(("mmproj", "mtp-", "mtp_", "draft")) or "-mtp-head" in name or "imatrix" in name


def groups(tree: list[dict]) -> list[FileGroup]:
    """Group .gguf files into runnable models, joining the shards of split ones."""
    singles, shards = [], {}
    for item in tree:
        path = item["path"]
        if not path.lower().endswith(".gguf") or is_extra(path):
            continue
        match = _SHARD.match(path.rsplit("/", 1)[-1])
        if match:
            key = (path.rsplit("/", 1)[0] if "/" in path else "", match["stem"], int(match["count"]))
            shards.setdefault(key, []).append((int(match["index"]), item))
        else:
            singles.append(item)
    found = []
    for item in singles:
        stem = item["path"].rsplit("/", 1)[-1][:-5]
        found.append(FileGroup(quant_of(item["path"]) or stem, [item], stem))
    for (_folder, stem, count), members in shards.items():
        members.sort(key=lambda pair: pair[0])
        if [index for index, _ in members] != list(range(1, count + 1)):
            continue  # an incomplete split cannot be loaded
        found.append(FileGroup(quant_of(stem) or stem, [item for _, item in members], stem))
    found.sort(key=lambda group: -group.total_bytes)
    return found


def projectors(tree: list[dict]) -> list[dict]:
    """Vision projectors in the repository, best precision first."""
    rank = {"BF16": 0, "F16": 0, "F32": 1, "Q8_0": 2}
    found = [item for item in tree if item["path"].lower().endswith(".gguf") and is_projector(item["path"])]
    return sorted(found, key=lambda item: rank.get(quant_of(item["path"]), 5))


def file_url(repo: str, path: str, revision: str = "main") -> str:
    return f"{HF}/{repo}/resolve/{urllib.parse.quote(revision, safe='')}/{urllib.parse.quote(path)}"


def choose(found: list[FileGroup], link: Link) -> list[FileGroup]:
    """The groups a link points at. A link to a repository returns every group."""
    if link.path.lower().endswith(".gguf"):
        chosen = [group for group in found if any(item["path"] == link.path for item in group.files)]
        if not chosen:
            raise KitError(f"{link.path} is not a model file in {link.repo} (projectors and draft "
                           "heads are picked up with their model).")
        return chosen
    if link.path:
        prefix = link.path.rstrip("/") + "/"
        found = [group for group in found if group.files[0]["path"].startswith(prefix)]
    if link.quant:
        chosen = [group for group in found if group.label.upper() == link.quant
                  or group.label.upper().endswith(link.quant)]
        if not chosen:
            have = ", ".join(sorted({group.label for group in found})) or "none"
            raise KitError(f"{link.repo} has no {link.quant} file. It has: {have}")
        return chosen
    return found


def search(query: str = "", limit: int = 20, sort: str = "trendingScore", token: str | None = None) -> list[dict]:
    """GGUF text-generation repositories, most relevant first."""
    params = {"filter": "gguf", "sort": sort, "direction": "-1", "limit": str(limit)}
    if query:
        params["search"] = query
    else:
        params["pipeline_tag"] = "text-generation"
    hits = http_json(f"{HF}/api/models?{urllib.parse.urlencode(params)}", token)
    return [{"repo": hit.get("id") or hit.get("modelId"), "downloads": hit.get("downloads", 0),
             "likes": hit.get("likes", 0), "gated": bool(hit.get("gated")),
             "pipeline": hit.get("pipeline_tag", "")}
            for hit in hits if hit.get("id") or hit.get("modelId")]
