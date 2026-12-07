#!/usr/bin/env python3
"""mypy ratchet: fail CI when lib/tools has type errors not in the baseline.

Baseline is lib/mypy-baseline.txt (one `path: [code] message` per line, line
numbers stripped so unrelated edits don't churn it). Fixing errors is always
fine; run with --update to shrink the baseline. New errors fail.
"""
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

BASELINE = Path(__file__).resolve().parent.parent / "lib" / "mypy-baseline.txt"
LINE = re.compile(r"^(?P<path>[^:\n]+):\d+: error: (?P<msg>.*?)\s+\[(?P<code>[\w-]+)\]$")


def current() -> Counter:
    r = subprocess.run(
        [sys.executable, "-m", "mypy", "lib/tools", "--ignore-missing-imports",
         "--no-error-summary", "--hide-error-context"],
        capture_output=True, text=True)
    # mypy exits 0 (clean) or 1 (type errors). Anything else = it did not run
    # properly (missing, crashed, usage error): fail closed, never report OK.
    if r.returncode not in (0, 1):
        sys.exit(f"::error::mypy failed to run (exit {r.returncode}):\n{r.stderr or r.stdout}")
    # `python -m mypy` with mypy missing also exits 1 (stderr "No module named
    # mypy", empty stdout). A real exit-1 run always emits >=1 `error:` line.
    if r.returncode == 1 and ": error:" not in r.stdout:
        sys.exit(f"::error::mypy exited 1 but reported no errors (not installed?):\n{r.stderr or r.stdout}")
    return parse(r.stdout)


def parse(out: str) -> Counter:
    c: Counter = Counter()
    for ln in out.splitlines():
        m = LINE.match(ln)
        if m:
            c[f"{m['path']}: [{m['code']}] {m['msg']}"] += 1
        elif ": error:" in ln:
            sys.exit(f"::error::unparseable mypy error line (ratchet cannot count it): {ln}")
    return c


def main() -> int:
    cur = current()
    if "--update" in sys.argv:
        old = Counter(BASELINE.read_text().splitlines()) if BASELINE.exists() else Counter()
        grown = cur - old
        if grown:  # shrink-only: never absorb new errors into the baseline
            print(f"::error::refusing --update: {sum(grown.values())} new mypy error(s) would be added; fix them first")
            return 1
        BASELINE.write_text("".join(f"{k}\n" for k in sorted(cur.elements())))
        print(f"baseline written: {sum(cur.values())} errors")
        return 0
    base = Counter(BASELINE.read_text().splitlines()) if BASELINE.exists() else Counter()
    new = cur - base
    if new:
        print(f"::error::{sum(new.values())} new mypy error(s) not in lib/mypy-baseline.txt:")
        for k in sorted(new.elements()):
            print("  " + k)
        return 1
    fixed = sum((base - cur).values())
    print(f"mypy ratchet OK: {sum(cur.values())} errors (baseline {sum(base.values())}"
          + (f"; {fixed} fixed — run with --update to tighten)" if fixed else ")"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
