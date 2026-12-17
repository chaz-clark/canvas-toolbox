#!/usr/bin/env python3
"""canvas_api_watch.py: notice when Canvas changes the API docs the toolkit relies on (#922).

Canvas generates its API reference (canvas.instructure.com/doc/api/*.html) from its
own code every day, so a change in a page's content is a change in the API. This
fetches each page named in canvas_api_watch_pages.txt, keeps its main content as
text (the daily "Generated on" date removed), saves it to --out, and compares it with
an earlier run's copy (--previous). It writes a Markdown report of the pages that
changed, failed to load, or moved, and prints whether anything did.

Canvas releases monthly: to its beta site about a month before production, which
comes on a Saturday, usually the third. The weekly run (Mondays,
.github/workflows/canvas-api-watch.yml) catches each within days. Public pages only:
no token, no course data. Standard library only, so the workflow needs no install.

    python scripts/canvas_api_watch.py --out snapshot --previous prev --report report.md
"""
from __future__ import annotations

import argparse
import difflib
import html
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://canvas.instructure.com/doc/api/"
PAGES = Path(__file__).with_name("canvas_api_watch_pages.txt")
AGENT = "canvas-toolbox-api-watch (+https://github.com/chaz-clark/canvas-toolbox)"
DIFF_LINES = 60  # per page, in the report


def page_names(path: Path = PAGES) -> list[str]:
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.startswith("#")]


def page_text(raw: str) -> str:
    """The page's main content as text, one block per line, without what changes
    every day (the footer's generation date) or the sidebar's list of every page."""
    m = re.search(r'<div[^>]*id="content"[^>]*>(.*?)<div[^>]*id="footer"', raw, re.S)
    body = m.group(1) if m else raw
    body = re.sub(r"<(script|style)\b.*?</\1>", "", body, flags=re.S | re.I)
    body = re.sub(r"<(br|/p|/div|/h\d|/li|/tr|/pre)[^>]*>", "\n", body, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", body))
    text = re.sub(r"Generated on [^\n]*", "", text)
    lines = (re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in text.splitlines())
    return "\n".join(ln for ln in lines if ln) + "\n"


def fetch(name: str, timeout: int = 60) -> tuple[str | None, str]:
    """(text, note). text is None when the page couldn't be read as itself; note
    says why, or where it moved."""
    url = f"{BASE}{name}.html"
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            final = resp.geturl()
    except urllib.error.HTTPError as exc:
        return None, f"HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return None, f"didn't load ({type(exc).__name__})"
    if final.rstrip("/") != url:
        return None, f"moved to {final}"
    return page_text(raw), ""


def compare(name: str, old: str | None, new: str) -> str | None:
    """A Markdown section for a changed page, or None when unchanged."""
    if old is None:
        return f"### {name}\nNew to the watch list (no earlier copy).\n"
    if old == new:
        return None
    diff = list(difflib.unified_diff(old.splitlines(), new.splitlines(), "before", "now",
                                     n=1, lineterm=""))
    shown = diff[:DIFF_LINES]
    more = f"\n… {len(diff) - DIFF_LINES} more diff lines" if len(diff) > DIFF_LINES else ""
    return (f"### [{name}]({BASE}{name}.html)\n```diff\n" + "\n".join(shown) +
            f"\n```{more}\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True, help="where this run's copies go")
    ap.add_argument("--previous", type=Path, help="an earlier run's copies, to compare")
    ap.add_argument("--report", type=Path, required=True, help="the Markdown report")
    args = ap.parse_args(argv)

    args.out.mkdir(parents=True, exist_ok=True)
    first_run = not (args.previous and args.previous.is_dir()
                     and any(args.previous.glob("*.txt")))
    changed, failed = [], []
    for name in page_names():
        text, note = fetch(name)
        if text is None:
            failed.append(f"- **{name}**: {note}")
            old = args.previous / f"{name}.txt" if args.previous else None
            if old and old.is_file():  # keep last week's copy to compare next time
                (args.out / f"{name}.txt").write_text(old.read_text(encoding="utf-8"),
                                                      encoding="utf-8")
            continue
        (args.out / f"{name}.txt").write_text(text, encoding="utf-8")
        if first_run:
            continue
        old_path = args.previous / f"{name}.txt"  # type: ignore[operator]
        section = compare(name, old_path.read_text(encoding="utf-8")
                          if old_path.is_file() else None, text)
        if section:
            changed.append(section)

    parts = []
    if first_run:
        parts.append("First run: copies saved, nothing to compare yet.")
    if changed:
        parts.append(f"## Changed ({len(changed)})\nRead each change against "
                     "`lib/agents/knowledge/canvas_api_knowledge.md` and "
                     "`canvas_api_lessons_learned.md`, and against the tools that use it.\n")
        parts.extend(changed)
    if failed:
        parts.append(f"## Couldn't read ({len(failed)})\nA page that moved or failed is "
                     "never skipped silently: update `scripts/canvas_api_watch_pages.txt` "
                     "or the address here if the docs moved.\n" + "\n".join(failed) + "\n")
    args.report.write_text("\n".join(parts) + "\n", encoding="utf-8")
    news = bool(changed or failed)
    print(f"changed={'true' if news else 'false'}")
    print(f"{len(changed)} changed, {len(failed)} couldn't be read"
          + (" (first run)" if first_run else ""), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
