"""Every link in our docs, skills and knowledge files leads to a file that's in the repo and a
heading that's in it. A pointer to a heading that was renamed sends an AI tool nowhere, and it
says nothing about it (the 3.0 retro found 8 of those and about 20 missing files)."""
import posixpath
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# History keeps the links it was written with. The slash commands' links start from where they're copied.
SKIP = ("CHANGELOG.md", "lib/marketing/README-LEGACY", "scaffold/.claude/", ".claude/", ".agents/", "handoffs/")
_FENCE = re.compile(r"(?ms)^\s*(```|~~~).*?^\s*\1")


def _slug(heading: str) -> str:
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", re.sub(r"<[^>]+>", "", heading))
    return re.sub(r"[^\w\- ]", "", text.replace("`", "").replace("*", "").strip().lower()).replace(" ", "-")


def anchors(text: str) -> set:
    text, seen, out = _FENCE.sub("", text), {}, set()
    out |= set(re.findall(r'(?:id|name)="([^"]+)"', text))
    for h in re.findall(r"(?m)^ {0,3}#{1,6}\s+(.+?)\s*#*$", text):
        n = seen[_slug(h)] = seen.get(_slug(h), -1) + 1
        out.add(f"{_slug(h)}-{n}" if n else _slug(h))
    return out


def broken(name: str, text: str, tracked: set, root: Path = ROOT) -> list:
    out = []
    text = re.sub(r"`[^`\n]*`", "x", _FENCE.sub("", text))
    for target in re.findall(r"\]\(<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\)", text):
        if re.match(r"[a-z]+:", target):
            continue
        path, _, heading = target.partition("#")
        full = posixpath.normpath(posixpath.join(posixpath.dirname(name), path)) if path else name
        if full not in tracked and not any(t.startswith(full.rstrip("/") + "/") for t in tracked):
            out.append(f"{name}: {target} (no such file in the repo)")
        elif heading and full.endswith(".md") and heading not in anchors((root / full).read_text(encoding="utf-8")):
            out.append(f"{name}: {target} (no such heading)")
    return out


def test_every_link_leads_somewhere():
    tracked = set(subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True,
                                 check=True).stdout.splitlines())
    docs = [f for f in tracked if f.endswith(".md") and not f.startswith(SKIP)]
    assert len(docs) > 50
    bad = [b for f in sorted(docs) for b in broken(f, (ROOT / f).read_text(encoding="utf-8"), tracked)]
    assert not bad, "\n".join(bad)


def test_it_catches_a_missing_file_and_a_renamed_heading(tmp_path):
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "b.md").write_text("# New name\n")
    text = "[a](in/b.md#old-name) [b](gone.md \"t\") [c](in/b.md#new-name) [f](in/) [d](https://x.org) `[e](nope.md)`"
    got = broken("a.md", text, {"a.md", "in/b.md"}, tmp_path)
    assert [g.split(" (")[0] for g in got] == ["a.md: in/b.md#old-name", "a.md: gone.md"]


def test_no_doc_names_the_discipline_file_where_it_isnt():
    docs = subprocess.run(["git", "grep", "-lE", r"make-ai-agents/knowledge/|three_domains_framework\.md", "--",
                           "lib/agents", "skills", "knowledge", ".github", "AGENTS.md"], cwd=ROOT,
                          capture_output=True, text=True).stdout
    assert docs == ""
