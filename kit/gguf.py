"""Read the metadata at the start of a GGUF file, locally or over HTTP.

Only the header is needed to price a model: layer count, embedding width,
attention heads, native context and whether it is a mixture of experts. Over
HTTP the header is fetched with Range requests, so nothing is downloaded.
"""

from __future__ import annotations

import http.client
import math
import struct
import urllib.error
from pathlib import Path

from .util import KitError, open_url

MAGIC = b"GGUF"
_SCALARS = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}
STRING, ARRAY = 8, 9
# Arrays this long are vocabularies and merges. Their values are skipped, not kept.
KEEP_ARRAY = 64
MAX_HEADER = 96 << 20
MAX_DEPTH = 4          # arrays of arrays: real files use one level
MAX_PAIRS = 100_000


class _Source:
    """Sequential reader over a growing prefix of the file."""

    def __init__(self, fetch):
        self._fetch = fetch
        self._data = b""
        self._pos = 0

    def read(self, count: int) -> bytes:
        end = self._pos + count
        if end > MAX_HEADER:
            raise KitError("GGUF header is larger than 96 MB; cannot price this file")
        while len(self._data) < end:
            more = self._fetch(len(self._data), max(4 << 20, end - len(self._data)))
            if not more:
                raise KitError("GGUF file ends inside its header")
            self._data += more
        chunk = self._data[self._pos:end]
        self._pos = end
        return chunk

    def skip(self, count: int) -> None:
        self.read(count)


def _value(src: _Source, kind: int, keep: bool = True, depth: int = 0):
    if depth > MAX_DEPTH:
        raise KitError("GGUF header nests arrays too deeply; refusing it")
    if kind in _SCALARS:
        fmt = _SCALARS[kind]
        return struct.unpack(fmt, src.read(struct.calcsize(fmt)))[0]
    if kind == STRING:
        length = struct.unpack("<Q", src.read(8))[0]
        raw = src.read(length)
        return raw.decode("utf-8", "replace") if keep else None
    if kind == ARRAY:
        inner, count = struct.unpack("<IQ", src.read(12))
        keep_items = keep and count <= KEEP_ARRAY
        if inner in _SCALARS and not keep_items:
            src.skip(struct.calcsize(_SCALARS[inner]) * count)
            return None
        items = [_value(src, inner, keep_items, depth + 1) for _ in range(count)]
        return items if keep_items else None
    raise KitError(f"unknown GGUF value type {kind}")


def _parse(src: _Source) -> dict:
    if src.read(4) != MAGIC:
        raise KitError("not a GGUF file")
    version, _tensors, pairs = struct.unpack("<IQQ", src.read(20))
    if version < 2:
        raise KitError(f"GGUF version {version} is too old")
    if pairs > MAX_PAIRS:
        raise KitError("GGUF header claims an absurd number of entries; refusing it")
    meta = {}
    for _ in range(pairs):
        key = _value(src, STRING)
        kind = struct.unpack("<I", src.read(4))[0]
        value = _value(src, kind)
        if value is not None:
            meta[key] = value
    return meta


# A header is untrusted input. Whatever goes wrong while reading one is reported the same way.
_BAD = (struct.error, RecursionError, ValueError, OverflowError, MemoryError, UnicodeError, TypeError)


def _guarded(fetch, what: str) -> dict:
    try:
        return _parse(_Source(fetch))
    except _BAD as error:
        raise KitError(f"{what} is not a readable GGUF file ({type(error).__name__})") from error


def read_local(path: Path) -> dict:
    try:
        with open(path, "rb") as handle:
            def fetch(offset: int, count: int) -> bytes:
                handle.seek(offset)
                return handle.read(count)
            return _guarded(fetch, path.name)
    except OSError as error:
        raise KitError(f"cannot read {path}: {error}") from error


def read_remote(url: str, token: str | None = None) -> dict:
    def fetch(offset: int, count: int) -> bytes:
        try:
            with open_url(url, token=token, headers={"Range": f"bytes={offset}-{offset + count - 1}"}) as reply:
                if reply.status != 206:
                    # A server that ignores Range would stream the whole model. Do not read it.
                    raise KitError(f"{url} does not support partial reads, so its header cannot be inspected")
                return reply.read(count)
        except urllib.error.HTTPError as error:
            raise KitError(f"could not read the header of {url}: HTTP {error.code}") from error
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as error:
            raise KitError(f"could not read the header of {url}: {error}") from error
    return _guarded(fetch, url.rsplit("/", 1)[-1])


def _number(value, default: int = 0) -> int:
    """A count from a metadata value. Some models store one number per layer."""
    def whole(item) -> int | None:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        if isinstance(item, float) and not math.isfinite(item):
            return None
        return int(item) if abs(item) < 1 << 62 else None

    if isinstance(value, (list, tuple)):
        numbers = [number for number in map(whole, value) if number is not None]
        return max(numbers) if numbers else default
    number = whole(value)
    return default if number is None else number


def profile(meta: dict) -> dict:
    """The numbers a fit estimate needs, from raw metadata. Missing values are 0."""
    arch = str(meta.get("general.architecture", ""))

    def field(name):
        return _number(meta.get(f"{arch}.{name}"))

    layers = field("block_count")
    width = field("embedding_length")
    heads = field("attention.head_count") or 1
    kv_heads = field("attention.head_count_kv") or heads
    key_len = field("attention.key_length") or (width // heads if heads else 0)
    value_len = field("attention.value_length") or key_len
    return {
        "architecture": arch,
        "name": str(meta.get("general.name", "")),
        "layers": layers, "width": width, "kv_heads": kv_heads,
        "key_length": key_len, "value_length": value_len,
        "native_context": field("context_length"),
        "experts": field("expert_count"),
        "experts_used": field("expert_used_count"),
        "file_type": meta.get("general.file_type"),
        "split_count": _number(meta.get("split.count")),
        "has_chat_template": "tokenizer.chat_template" in meta,
        "parameters": _number(meta.get("general.parameter_count")),
    }
