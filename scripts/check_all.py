#!/usr/bin/env python3
"""The tests, ruff, mypy and package checks, at the same time.

    uv run python scripts/check_all.py --changed   # while working and before a PR
    uv run python scripts/check_all.py             # everything: GitHub runs this on every PR

--changed runs the tests this branch needs: the test files it changed, those that name a file it
changed, and the quick ones that look through the whole repo (is a new tool listed everywhere?).
It can miss a test that a change breaks from further away; GitHub's full run, which has to pass
before a merge, catches that. ruff, mypy and the package checks always run in full.

The test files are split into parts, longest first, and run as many at a time as there are
processors; a file that takes long is itself shared among several parts. GitHub alone compiles every tool, asks each for `--help`, checks the workflow files
(actionlint), and runs the Rust, Windows and Mac jobs. Prints what failed, then one line; exit 1
if anything failed. The seconds each file took are kept in .venv/ to split the next run evenly.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECONDS = ROOT / ".venv" / "check_all_seconds.json"
PYTEST = ["-q", "-p", "no:cacheprovider"]
CHECKS = {
    "ruff": ["-m", "ruff", "check", "."],
    "mypy ratchet": ["scripts/mypy_ratchet.py"],
    "packages": ["lib/tools/package_validate.py", "--allow-empty"],
    "package catalog": ["lib/tools/package_catalog.py", "--check"],
    "skills": ["lib/tools/generate_adapters.py", "--check"],
}


LONG = 10.0  # seconds: a test file that takes longer is shared among parts of about this length


class Share:
    """For pytest: run only every k-th test of a file, from the i-th."""

    def __init__(self, i: int, k: int) -> None:
        self.i, self.k = i, k

    def pytest_collection_modifyitems(self, items: list) -> None:
        items[:] = items[self.i::self.k]


def shares(files: list[str], seconds: dict[str, float]) -> tuple[list[str], list[tuple[str, int, int]]]:
    """The files to run whole, and (file, i, k) for each share of a long one."""
    long = {f: min(12, int(seconds[f] // LONG) + 1) for f in files if seconds.get(f, 0) > LONG}
    return [f for f in files if f not in long], [(f, i, k) for f, k in long.items() for i in range(k)]


def split(files: list[str], seconds: dict[str, float], n: int) -> list[list[str]]:
    """The files in n parts of about equal time, longest first; each file in one part."""
    parts: list[list[str]] = [[] for _ in range(n)]
    load = [0.0] * n
    for f in sorted(files, key=lambda f: (-seconds.get(f, 1.0), f)):
        i = load.index(min(load))
        parts[i].append(f)
        load[i] += seconds.get(f, 1.0)
    return [p for p in parts if p]


QUICK = 3.0  # seconds: a test file that looks through the whole repo runs every time if it's under this
_LOOKS_AT_ALL = re.compile(r"glob\(|ls-files|iterdir\(")
_OWN_AGENTS = re.compile(r"""(ROOT|REPO|parents\[2\])\s*/\s*["']AGENTS\.md""")
# What other programs rely on is read from every tool by a script, not by the test (#1177).
_READS_TOOLS = re.compile(r"import outside_surface\b")
_EVERY_PR = {"CHANGELOG.md", "WHATS_NEW.md", "pyproject.toml", "uv.lock", "plugin.json"}


def changed() -> list[str]:
    """Every file this branch changed since it left main, committed or not."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True,
                              encoding="utf-8").stdout
    since = git("merge-base", "HEAD", "origin/main").strip()
    names = git("diff", "--name-only", "--no-renames", "-z", since)
    return [f for f in (names + git("ls-files", "-o", "--exclude-standard", "-z")).split("\0") if f]


def needed(files: dict[str, str], changes: list[str], seconds: dict[str, float]) -> list[str]:
    """The test files these changes need, from {test file: its text}."""
    if any(f.endswith("conftest.py") for f in changes):
        return list(files)
    paths = [Path(f) for f in changes if Path(f).name not in _EVERY_PR]
    # A tool or a test's helper goes by its module name; "SKILL.md", "manifest.yaml" and
    # "README.md" say too little, so those go with their folder.
    names = {p.stem if p.suffix == ".py" else
             f"{p.parent.name}/{p.name}" if p.name in ("SKILL.md", "manifest.yaml", "README.md") else p.name for p in paths}
    # Most tests make a course folder with its own AGENTS.md; only some read the toolkit's.
    toolkits_own = "AGENTS.md" in changes
    names.discard("AGENTS.md")
    tools = any(f.startswith("lib/tools/") for f in changes)
    named = re.compile("|".join(rf"(?<!\w){re.escape(n)}(?!\w)" for n in sorted(names)) or r"(?!)")
    return [f for f, text in files.items()
            if f in changes or named.search(text) or (tools and _READS_TOOLS.search(text)) or (toolkits_own and _OWN_AGENTS.search(text))
            or (_LOOKS_AT_ALL.search(text) and seconds.get(f, 1.0) < QUICK)]


def times(report: Path) -> dict[str, float]:
    """Seconds for each test file, from pytest's report."""
    out: dict[str, float] = {}
    for case in ET.parse(report).iter("testcase"):
        name = next((p for p in case.get("classname", "").split(".") if p.startswith("test_")), None)
        if name:
            f = f"lib/tests/{name}.py"
            out[f] = out.get(f, 0.0) + float(case.get("time", 0))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--changed", action="store_true", help="only the tests this branch's changes need")
    ap.add_argument("--share", nargs=3, metavar=("I", "K", "REPORT"), help=argparse.SUPPRESS)
    ap.add_argument("file", nargs="?", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.share:  # one share of a long file, started by the run below
        import pytest
        i, k, report = args.share
        sys.path.insert(0, str(ROOT))  # as `python -m pytest` does
        return int(pytest.main([*PYTEST, f"--junitxml={report}", args.file], plugins=[Share(int(i), int(k))]))
    began = time.monotonic()
    files = [p.relative_to(ROOT).as_posix() for p in (ROOT / "lib/tests").rglob("test_*.py")
             if not p.name.startswith("test_sprint")]  # those need a real Canvas
    try:
        seconds = json.loads(SECONDS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seconds = {}
    every = len(files)
    if args.changed:
        files = needed({f: (ROOT / f).read_text(encoding="utf-8") for f in files}, changed(), seconds)
    at_once = max(2, min(os.cpu_count() or 2, 10))
    whole, shared = shares(files, seconds)
    parts = split(whole, seconds, at_once * 3)
    with tempfile.TemporaryDirectory() as tmp:
        jobs = {f"{f}, {i + 1} of {k}": ["scripts/check_all.py", "--share", str(i), str(k),
                                         f"{tmp}/s{n}.xml", f] for n, (f, i, k) in enumerate(shared)}
        jobs |= CHECKS
        for i, part in enumerate(parts):
            jobs[f"tests, part {i + 1}"] = ["-m", "pytest", *PYTEST, f"--junitxml={tmp}/{i}.xml", *part]

        def run(job: list[str]) -> subprocess.CompletedProcess:
            return subprocess.run([sys.executable, *job], cwd=ROOT, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                  encoding="utf-8", errors="replace")
        failed = []
        with ThreadPoolExecutor(at_once) as pool:
            for name, done in zip(jobs, pool.map(run, jobs.values())):
                if done.returncode:
                    failed.append(name)
                    print(f"\n===== {name} =====\n{done.stdout[-12000:]}")
        tests = 0
        took: dict[str, float] = {}
        for report in Path(tmp).glob("*.xml"):
            for f, s in times(report).items():
                took[f] = took.get(f, 0.0) + s
            tests += sum(1 for _ in ET.parse(report).iter("testcase"))
    seconds.update(took)
    SECONDS.parent.mkdir(exist_ok=True)
    SECONDS.write_text(json.dumps(seconds), encoding="utf-8")
    print(f"{'FAILED: ' + ', '.join(failed) if failed else 'All passed'}. {tests} tests in "
          f"{len(files)}{f' of {every}' if args.changed else ''} files and {len(CHECKS)} checks, "
          f"{time.monotonic() - began:.0f} s."
          + (" GitHub runs every test before the merge." if args.changed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
