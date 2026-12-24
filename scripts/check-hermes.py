#!/usr/bin/env python3
"""For maintainers: look at newer Hermes releases, and try one with our patches before pinning it.

    scripts/check-hermes.py --checkout ~/coworker/hermes-agent                 what is new, security fixes first
    scripts/check-hermes.py --checkout ~/coworker/hermes-agent --try v1.0.8    patch and test it in a temporary copy
    scripts/check-hermes.py --checkout ~/coworker/hermes-agent --try v1.0.8 --write    and pin it when that passes

``--checkout`` is any Hermes checkout; only its history is copied, and it is never changed. The tests need
``--python``, a Python with Hermes's packages and pytest. docs/about/hermes-updates.md describes the whole path.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
PINS = PROJECT / "config" / "versions.json"
PATCHES = PROJECT / "patches" / "hermes-agent"
SECURITY = re.compile(r"\b(secur\w*|vulnerab\w*|CVE-\d|GHSA|inject\w*|traversal|sandbox escape|ssrf|xss|redact\w*|leak\w*|"
                      r"approval|allowlist|untrusted|privilege|sanitiz\w*)\b", re.IGNORECASE)


def git(folder: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=False)
    if check and done.returncode:
        raise SystemExit(f"git {' '.join(args)[:120]} failed:\n{(done.stderr or done.stdout).strip()[-1500:]}")
    return done


def version(tag: str) -> tuple:
    return tuple(int(part) for part in re.findall(r"\d+", tag)[:3])


def copy_of(checkout: Path, work: Path) -> Path:
    """The history of ``checkout`` in a folder of its own, so that nothing here can touch an install."""
    copy = work / "hermes-agent"
    copy.mkdir()
    shutil.copytree(checkout / ".git", copy / ".git", symlinks=True)
    git(copy, "stash", "clear")
    return copy


def releases(copy: Path, pinned: str) -> list[str]:
    git(copy, "fetch", "--quiet", "--filter=blob:none", "--tags", "--force", "origin")
    tags = [tag for tag in git(copy, "tag", "--list", "v*").stdout.split() if re.fullmatch(r"v\d+\.\d+\.\d+", tag)]
    # Before 1.0 the tags were dates, such as v2026.3.12.
    return sorted((tag for tag in tags if version(pinned) < version(tag) < (1000,)), key=version)


def show_new(copy: Path, pin: dict) -> None:
    found = releases(copy, pin["version"])
    print(f"pinned: {pin['version']} ({pin['commit'][:10]})")
    if not found:
        print("There is no newer release.")
        return
    since = pin["commit"]
    for tag in found:
        count = git(copy, "rev-list", "--count", "--no-merges", f"{since}..{tag}").stdout.strip()
        day = git(copy, "log", "-1", "--format=%cs", tag).stdout.strip()
        print(f"\n{tag}   {day}, {count} commits since the one before")
        subjects = git(copy, "log", "--no-merges", "--format=%h %s", f"{since}..{tag}").stdout.splitlines()
        notable = [line for line in subjects if SECURITY.search(line) and re.search(r"\b(fix|sec)", line, re.IGNORECASE)]
        for line in notable[:40]:
            print("  " + line[:150])
        if len(notable) > 40:
            print(f"  ... and {len(notable) - 40} more: git log {since[:10]}..{tag}")
        since = tag


def apply(copy: Path, commit: str, patches: list[str]) -> list[str]:
    """Check ``commit`` out clean and apply our patches. Returns what does not apply."""
    git(copy, "checkout", "--quiet", "--force", "--detach", commit)
    git(copy, "clean", "-fdq")
    refused = []
    for name in patches:
        done = git(copy, "apply", "--3way", str(PATCHES / name), check=False)
        conflicts = git(copy, "diff", "--name-only", "--diff-filter=U").stdout.split()
        errors = [line.removeprefix("error: ") for line in done.stderr.splitlines() if line.startswith("error:")]
        if done.returncode:
            refused += [f"{name}: {item}" for item in (conflicts or errors or ["does not apply"])]
            break
    return refused


def run_tests(copy: Path, python: str, tests: list[str], work: Path, workers: int) -> tuple[set[str], str]:
    """The names of the failing tests, and pytest's last line."""
    there = [test for test in tests if (copy / test.split("::")[0]).exists()]
    home = Path(tempfile.mkdtemp(dir=work))
    env = {**os.environ, "HERMES_HOME": str(home), "PYTHONPATH": os.pathsep.join(filter(None, (str(copy), os.environ.get("PYTHONPATH")))),
           "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([python, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-n", str(workers), *there], cwd=copy, env=env,
                          capture_output=True, text=True, check=False)
    failed = {re.split(r" - |\s", line.split(" ", 1)[1])[0] for line in done.stdout.splitlines()
              if re.match(r"(FAILED|ERROR) tests/", line)}
    return failed, (done.stdout.strip().splitlines() or [done.stderr.strip()[-300:]])[-1]


def patched_tests(patches: list[str]) -> list[str]:
    """The Hermes tests our patches add or change: the ones that say whether our part works."""
    names = set()
    for name in patches:
        names.update(re.findall(r"^\+\+\+ b/(tests/\S*test_\S+\.py)", (PATCHES / name).read_text(encoding="utf-8"), re.MULTILINE))
    return sorted(names)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--checkout", required=True, type=Path, help="a Hermes checkout to take the history from")
    parser.add_argument("--try", dest="tag", help="apply our patches to this release or commit and run the tests")
    parser.add_argument("--python", default=sys.executable, help="a Python with Hermes's packages, pytest and pytest-xdist")
    parser.add_argument("--tests", nargs="*", default=[], help="more Hermes tests to run, besides those in our patches")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--write", action="store_true", help="pin the tried release when everything passed")
    args = parser.parse_args()
    pins = json.loads(PINS.read_text(encoding="utf-8"))
    pin = pins["hermes-agent"]
    checkout = args.checkout.expanduser().resolve()
    if not (checkout / ".git").is_dir():
        raise SystemExit(f"{checkout} is not a Hermes checkout")
    with tempfile.TemporaryDirectory(prefix="check-hermes-") as folder:
        work = Path(folder)
        copy = copy_of(checkout, work)
        if not args.tag:
            show_new(copy, pin)
            return 0
        git(copy, "fetch", "--quiet", "--filter=blob:none", "--tags", "--force", "origin")
        commit = git(copy, "rev-parse", f"{args.tag}^{{commit}}").stdout.strip()
        print(f"{args.tag} is {commit}")
        tests = [*patched_tests(pin["patches"]), *args.tests]
        git(copy, "checkout", "--quiet", "--force", "--detach", commit)
        refused = apply(copy, commit, pin["patches"])
        if refused:
            print("The patches need work for this version:\n  " + "\n  ".join(refused))
            return 1
        print("patches: all apply")
        failed, line = run_tests(copy, args.python, tests, work, args.workers)
        print(f"tests with our patches: {line}")
        git(copy, "checkout", "--quiet", "--force", "--detach", commit)
        git(copy, "clean", "-fdq")
        known, line = run_tests(copy, args.python, tests, work, args.workers)
        print(f"the same tests without them: {line}")
        ours = sorted(failed - known)
        if ours:
            print("Failing only with our patches:\n  " + "\n  ".join(ours))
            return 1
        installer = git(copy, "show", f"{commit}:scripts/install.sh").stdout.encode()
        new = {**pin, "commit": commit, "version": args.tag.lstrip("v"),
               "installer_url": re.sub(r"[0-9a-f]{40}", commit, pin["installer_url"]),
               "installer_sha256": hashlib.sha256(installer).hexdigest()}
        print("Nothing fails because of our patches. The pin:\n" + json.dumps(new, indent=2))
        if args.write:
            pins["hermes-agent"] = new
            PINS.write_text(json.dumps(pins, indent=2) + "\n", encoding="utf-8")
            print(f"written to {PINS}. Next: a refresh on a copy of an install, then the changelog.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
