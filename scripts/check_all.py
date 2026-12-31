#!/usr/bin/env python3
"""The tests, ruff, mypy and package checks GitHub's `smoke-and-unit` runs, at the same time.

    uv run python scripts/check_all.py

The test files are split into parts of about equal length, one part for each processor, and run
beside ruff, the mypy ratchet and the package and skill checks. Nothing is skipped: every
test file GitHub runs is in exactly one part. GitHub alone compiles every tool, asks each for
`--help`, checks the workflow files (actionlint), and runs the Rust, Windows and Mac jobs. Prints what failed, then one line; exit 1 if
anything failed. The seconds each file took are kept in .venv/ to split the next run evenly.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECONDS = ROOT / ".venv" / "check_all_seconds.json"
CHECKS = {
    "ruff": ["-m", "ruff", "check", "."],
    "mypy ratchet": ["scripts/mypy_ratchet.py"],
    "packages": ["lib/tools/package_validate.py", "--allow-empty"],
    "package catalog": ["lib/tools/package_catalog.py", "--check"],
    "skills": ["lib/tools/generate_adapters.py", "--check"],
}


def split(files: list[str], seconds: dict[str, float], n: int) -> list[list[str]]:
    """The files in n parts of about equal time, longest first; each file in one part."""
    parts: list[list[str]] = [[] for _ in range(n)]
    load = [0.0] * n
    for f in sorted(files, key=lambda f: (-seconds.get(f, 1.0), f)):
        i = load.index(min(load))
        parts[i].append(f)
        load[i] += seconds.get(f, 1.0)
    return [p for p in parts if p]


def times(report: Path) -> dict[str, float]:
    """Seconds for each test file, from pytest's report."""
    out: dict[str, float] = {}
    for case in ET.parse(report).iter("testcase"):
        name = next((p for p in case.get("classname", "").split(".") if p.startswith("test_")), None)
        if name:
            f = f"lib/tests/{name}.py"
            out[f] = out.get(f, 0.0) + float(case.get("time", 0))
    return out


def main() -> int:
    began = time.monotonic()
    files = [p.relative_to(ROOT).as_posix() for p in (ROOT / "lib/tests").rglob("test_*.py")
             if not p.name.startswith("test_sprint")]  # those need a real Canvas
    try:
        seconds = json.loads(SECONDS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seconds = {}
    parts = split(files, seconds, max(2, min(os.cpu_count() or 2, 10)))
    with tempfile.TemporaryDirectory() as tmp:
        jobs = {name: args for name, args in CHECKS.items()}
        for i, part in enumerate(parts):
            jobs[f"tests, part {i + 1}"] = ["-m", "pytest", "-q", "-p", "no:cacheprovider",
                                            f"--junitxml={tmp}/{i}.xml", *part]
        running = {}
        for name, args in jobs.items():
            log = open(Path(tmp, name + ".txt"), "w+", encoding="utf-8")  # noqa: SIM115
            running[name] = (subprocess.Popen([sys.executable, *args], cwd=ROOT, stdout=log,
                                              stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL), log)
        failed = []
        for name, (process, log) in running.items():
            if process.wait():
                failed.append(name)
                log.seek(0)
                print(f"\n===== {name} =====\n{log.read()[-12000:]}")
            log.close()
        tests = 0
        for report in Path(tmp).glob("*.xml"):
            seconds.update(times(report))
            tests += sum(1 for _ in ET.parse(report).iter("testcase"))
    SECONDS.parent.mkdir(exist_ok=True)
    SECONDS.write_text(json.dumps(seconds), encoding="utf-8")
    print(f"{'FAILED: ' + ', '.join(failed) if failed else 'All passed'}. {tests} tests in "
          f"{len(files)} files and {len(CHECKS)} checks, {time.monotonic() - began:.0f} s.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
