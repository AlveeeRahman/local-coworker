#!/usr/bin/env python3
"""Fetch the site's pinned third-party files, and pack the built site for other websites to serve.

    python3 -I docs-site/package.py vendor
        Fetch each package named in requirements/docs/vendor.json, check it against the pinned hashes and
        copy the pinned files into docs/ (Mermaid, for the diagrams). Run it before `mkdocs build`.
        Without it the build still works, and Material loads Mermaid from unpkg.com as before.

    python3 -I docs-site/package.py pack SITE_DIR [OUT_DIR]
        Write OUT_DIR/local-coworker-docs.tar.gz (every file of the site under local-coworker-docs/)
        and OUT_DIR/docs-version.json ({"commit": ..., "built": ...}). OUT_DIR defaults to SITE_DIR.

    python3 -I docs-site/package.py rebase-404 SITE_DIR FROM_PATH TO_PATH
        MkDocs writes 404.html with absolute paths under the path of SITE_URL, because it is shown
        at any address. Point them at TO_PATH instead, for a copy served under another path (the
        GitHub Pages copy, after `pack` has packed the original).

    python3 -I docs-site/package.py check TARBALL [PREFIX] [--canonical URL]
        Serve the tarball under PREFIX (default /docs/local-coworker/) and fail on any link that does
        not load, on any script or stylesheet from another host, on a diagram page without the
        pinned Mermaid, and, with --canonical, on a canonical link that does not start with URL.

Every link in the built site is relative, so the tarball can be unpacked under any path.
"""
from __future__ import annotations

import base64
import functools
import hashlib
import html.parser
import http.server
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "requirements" / "docs" / "vendor.json"
NAME = "local-coworker-docs"
MERMAID = "assets/vendor/mermaid/mermaid.min.js"


def vendor() -> int:
    pins = json.loads(LOCK.read_text(encoding="utf-8"))
    for name, pin in pins.items():
        dest = ROOT / pin["dest"]
        wanted = {member: spec for member, spec in pin["files"].items()}
        if all(_sha256(dest / spec["to"]) == spec["sha256"] for spec in wanted.values()):
            print(f"{name} {pin['version']}: already in {pin['dest']}")
            continue
        with urllib.request.urlopen(pin["tarball"], timeout=120) as res:
            blob = res.read()
        algo, _, expected = pin["integrity"].partition("-")
        got = base64.b64encode(hashlib.new(algo, blob).digest()).decode()
        if got != expected:
            sys.exit(f"{name}: {pin['tarball']} does not match its pinned {algo} hash")
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
            for member, spec in wanted.items():
                f = tar.extractfile(member)
                if f is None:
                    sys.exit(f"{name}: {member} is not in the package")
                data = f.read()
                if hashlib.sha256(data).hexdigest() != spec["sha256"]:
                    sys.exit(f"{name}: {member} does not match its pinned sha256")
                (dest / spec["to"]).write_bytes(data)
        print(f"{name} {pin['version']}: wrote {', '.join(s['to'] for s in wanted.values())} to {pin['dest']}")
    return 0


def _sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def pack(site, out=None) -> int:
    site = Path(site)
    out = Path(out) if out else site
    out.mkdir(parents=True, exist_ok=True)
    tarball = out / f"{NAME}.tar.gz"
    own = {f"{NAME}.tar.gz", "docs-version.json"}
    tmp = out / f".{NAME}.tar.gz.tmp"
    with tarfile.open(tmp, "w:gz") as tar:
        for p in sorted(site.rglob("*")):
            rel = p.relative_to(site)
            if p.is_dir() or (len(rel.parts) == 1 and (rel.name in own or rel.name.startswith(f".{NAME}"))):
                continue
            info = tar.gettarinfo(str(p), arcname=f"{NAME}/{rel.as_posix()}")
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            with open(p, "rb") as f:
                tar.addfile(info, f)
    tmp.replace(tarball)
    sha = os.environ.get("GITHUB_SHA") or subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT, check=False).stdout.strip()
    meta = {"commit": sha, "built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    (out / "docs-version.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {tarball} ({tarball.stat().st_size} bytes) and {out / 'docs-version.json'} (commit {sha or 'unknown'})")
    return 0


class Links(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.found, self.loads, self.canonical, self.mermaid = [], [], None, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href")
            return
        if "mermaid" in (a.get("class") or "").split():
            self.mermaid = True
        for key in ("href", "src"):
            if a.get(key):
                self.found.append(a[key])
        if tag == "script" and a.get("src"):
            self.loads.append(a["src"])
        if tag == "link" and a.get("rel") in ("stylesheet", "preload", "modulepreload") and a.get("href"):
            self.loads.append(a["href"])


def rebase_404(site, old, new) -> int:
    page = Path(site) / "404.html"
    old, new = "/" + old.strip("/") + "/", "/" + new.strip("/") + "/"
    text = page.read_text(encoding="utf-8")
    rebased, count = re.subn(r'((?:href|src)=")' + re.escape(old), lambda m: m.group(1) + new, text)
    page.write_text(rebased, encoding="utf-8")
    print(f"{page}: {count} links moved from {old} to {new}")
    return 0 if count else 1


def check(tarball, prefix="/docs/local-coworker/", canonical=None) -> int:
    prefix = "/" + prefix.strip("/") + "/"
    problems, seen, pages = [], set(), 0
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp) / prefix.strip("/")
        site.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(tarball) as tar:
            tar.extractall(Path(tmp) / "unpack", filter="data")
        (Path(tmp) / "unpack" / NAME).rename(site)

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=tmp))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        root = f"http://127.0.0.1:{server.server_port}"
        for page in sorted(site.rglob("*.html")):
            rel = page.relative_to(site).as_posix()
            url = root + prefix + rel
            pages += 1
            parser = Links()
            parser.feed(page.read_text(encoding="utf-8", errors="replace"))
            if canonical and rel != "404.html" and not (parser.canonical or "").startswith(canonical):
                problems.append(f"{rel}: canonical {parser.canonical!r} is not under {canonical}")
            for load in parser.loads:
                if re.match(r"^(?:[a-z]+:|//)", load):
                    problems.append(f"{rel}: loads {load} from another host")
            if parser.mermaid and not any(load.endswith(MERMAID) for load in parser.loads):
                problems.append(f"{rel}: has a diagram but does not load {MERMAID}")
            for link in parser.found:
                if re.match(r"^(?:[a-z]+:|#|//)", link):
                    continue
                if link.startswith("/") and not (rel == "404.html" and link.startswith(prefix)):
                    problems.append(f"{rel}: absolute path {link}")
                    continue
                target = urllib.parse.urljoin(url, link).split("#")[0].split("?")[0]
                if target in seen:
                    continue
                seen.add(target)
                if not target.startswith(root + prefix):
                    problems.append(f"{rel}: leaves the prefix: {link}")
                    continue
                try:
                    quoted = urllib.parse.quote(target, safe=":/%")
                    with urllib.request.urlopen(urllib.request.Request(quoted, method="HEAD")) as r:
                        if r.status != 200:
                            problems.append(f"{rel}: {link} -> {r.status}")
                except urllib.error.HTTPError as e:
                    problems.append(f"{rel}: {link} -> {e.code}")
        server.shutdown()
    for p in problems:
        print("problem:", p)
    print(f"served under {prefix}: {pages} pages, {len(seen)} distinct links, {len(problems)} problems")
    return 1 if problems or pages == 0 else 0


def main(argv) -> int:
    if argv[:1] == ["vendor"] and len(argv) == 1:
        return vendor()
    if argv[:1] == ["pack"] and len(argv) in (2, 3):
        return pack(*argv[1:])
    if argv[:1] == ["rebase-404"] and len(argv) == 4:
        return rebase_404(*argv[1:])
    if argv[:1] == ["check"] and len(argv) >= 2:
        rest, canonical = list(argv[1:]), None
        if "--canonical" in rest:
            i = rest.index("--canonical")
            canonical = rest[i + 1] if i + 1 < len(rest) else sys.exit(__doc__)
            del rest[i:i + 2]
        if len(rest) not in (1, 2):
            sys.exit(__doc__)
        return check(*rest, canonical=canonical)
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
