"""#1052: what programs outside the toolkit rely on stays put. No network; fake data."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "lib" / "tools")]
import _update_ping as ping  # noqa: E402
import cb_report_bug  # noqa: E402
import outside_surface as o  # noqa: E402
import vote_feature  # noqa: E402

FIX = "uv run python scripts/outside_surface.py --write"


@pytest.fixture(scope="module")
def now():
    found = o.surface(ROOT)
    found.pop("messages")
    return found


@pytest.fixture(scope="module")
def pinned():
    return json.loads(o.PINNED.read_text(encoding="utf-8"))


def test_nothing_programs_rely_on_is_gone(pinned, now):
    assert o.missing(pinned, now) == [], "keep the old name working; a removal needs its own spec"


def test_what_is_new_is_in_the_list_too(pinned, now):
    assert o.missing(now, pinned) == [], f"add it: {FIX}"


def test_the_list_really_covers_the_tools(pinned):
    push = pinned["tools"]["grader_push.py"]
    assert {"--update", "--push", "--assignment-id"} <= set(push["flags"])  # --update is from a shared helper
    assert {0, 1} <= set(push["exit_codes"])
    assert pinned["packages"]["grading"]["tools"]["grader-push"]["approval"] == "always"
    assert "rubrics_knowledge.md" in pinned["knowledge"]


TOOL = """
import argparse, sys
def main():
    p = argparse.ArgumentParser(); p.add_argument("--update", "--push"); p.add_argument("course")
    print(f"Moved {1} dates")
    return 2 if p else finish()
def finish():
    rc = 3
    return rc
sys.exit(main())
"""
MANIFEST = "id: grading\ntools:\n- id: t\n  command: lib/tools/t.py\n  approval: always\n  summary: Does it.\n"


def _tree(root, tool=TOOL, manifest=MANIFEST, notes="# A\n## B\n```\n# not a heading\n```\n", name="t.py"):
    for path, text in ((f"lib/tools/{name}", tool), ("agent-packages/grading/manifest.yaml", manifest),
                       ("lib/agents/knowledge/k.md", notes)):
        (root / path).parent.mkdir(parents=True)
        (root / path).write_text(text)
    return o.surface(root)


def test_a_tool_is_read_whole(tmp_path):
    found = _tree(tmp_path)
    assert found["tools"]["t.py"] == {"flags": ["--push", "--update", "course"], "exit_codes": [2, 3]}
    assert found["knowledge"]["k.md"] == ["A", "B"]
    assert found["messages"]["t.py"] == ["Moved {} dates"]


@pytest.mark.parametrize("change, gone", [
    ({"tool": TOOL.replace(', "--push"', "")}, "tools/t.py/flags: --push"),
    ({"tool": TOOL.replace("rc = 3", "rc = 4")}, "tools/t.py/exit_codes: 3"),
    ({"name": "moved.py"}, "tools/t.py"),
    ({"manifest": MANIFEST.replace("always", "never")}, "packages/grading/tools/t/approval: always"),
    ({"manifest": MANIFEST.replace("  summary: Does it.\n", "")}, "packages/grading/tools/t/fields: summary"),
    ({"notes": "# A\n"}, "knowledge/k.md: B"),
])
def test_each_kind_of_removal_is_caught(tmp_path, change, gone):
    assert gone in o.missing(_tree(tmp_path / "old"), _tree(tmp_path / "new", **change))


def test_the_release_list_names_new_flags_and_reworded_messages(tmp_path):
    new = TOOL.replace('p.add_argument("course")', 'p.add_argument("course"); p.add_argument("--json")')
    got = o.changes(_tree(tmp_path / "a"), _tree(tmp_path / "b", tool=new.replace("Moved", "Changed")))
    assert got == {"added": ["tools/t.py/flags: --json"], "removed": [], "messages": {
        "t.py": {"added": ["Changed {} dates"], "removed": ["Moved {} dates"]}}}


def test_wording_kept_in_a_shared_constant_counts(tmp_path):
    notice = 'NOTICE = "an update is available, ask about it"\n'
    old = _tree(tmp_path / "a", name="_shared.py", tool=notice)
    new = _tree(tmp_path / "b", name="_shared.py", tool=notice.replace("ask about", "wait with"))
    assert list(o.changes(old, new)["messages"]) == ["_shared.py"]


def test_write_refuses_to_drop_something(tmp_path, monkeypatch, capsys):
    _tree(tmp_path)
    monkeypatch.setattr(o, "ROOT", tmp_path)
    monkeypatch.setattr(o, "PINNED", tmp_path / "data" / "list.json")
    assert o.main(["--write"]) == 0
    before = o.PINNED.read_text()
    (tmp_path / "lib/tools/t.py").write_text(TOOL.replace(', "--push"', ""))
    assert o.main(["--write"]) == 1
    assert "--push" in capsys.readouterr().err and o.PINNED.read_text() == before


# --- what is sent to the maintainer's services -----------------------------------------

class _Reply:
    status_code = 200
    text = "{}"

    def raise_for_status(self):
        pass

    def json(self):
        return {"count": 1}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def test_the_update_count(tmp_path, monkeypatch):
    monkeypatch.delenv("CB_UPDATE_PINGS_OFF", raising=False)
    monkeypatch.setattr(ping, "CHOICE_FILE", tmp_path / "choice.json")
    ping.save_choice(True)
    (tmp_path / ".git").mkdir()
    sent = []
    assert ping.report_update(tmp_path, "3.0.0", "nested",
                              opener=lambda req, timeout: sent.append(req) or _Reply()) == "sent"
    req = sent[0]
    assert re.fullmatch(r"https://canvas-toolbox-updates\.[a-z0-9]+\.workers\.dev/update", req.full_url)
    assert req.get_method() == "POST"
    assert req.headers["Content-type"] == "application/json"
    assert req.headers["User-agent"] == "canvas-toolbox-update/3.0.0"
    body = json.loads(req.data)
    assert set(body) == {"computer_id", "from_version", "to_version", "os", "layout"}
    assert body["layout"] == "nested"


@pytest.mark.parametrize("tool, layout", [("cb_update.py", "nested"), ("cb_flatten.py", "flat")])
def test_the_only_layouts_sent_are_flat_and_nested(tool, layout):
    src = (ROOT / "lib/tools" / tool).read_text(encoding="utf-8")
    sent = re.findall(r"report_update\(.*?\"(\w+)\"\)", src)
    assert sent and set(sent) == {layout}


def test_versions_are_plain_numbers():
    from __toolbox_version__ import __version__
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)


def test_a_vote(monkeypatch):
    sent = {}
    monkeypatch.setattr(vote_feature.requests, "post", lambda url, **k: sent.update(url=url, **k) or _Reply())
    monkeypatch.setattr(vote_feature.requests, "get", lambda url, **k: sent.update(read=url) or _Reply())
    vote_feature.vote("grade-forecast")
    assert re.fullmatch(r"https://canvas-toolbox-vote\.[a-z0-9]+\.workers\.dev/vote", sent["url"])
    assert set(sent["json"]) == {"feature_id", "user_hash", "source"} and sent["json"]["source"] == "cli"
    assert sent["headers"] == {"User-Agent": "canvas-toolbox-vote-cli/1.0"}


def test_the_feature_ids():
    assert {
        "grade-forecast", "engagement-early-warning", "bulk-reminder", "group-override-manager",
        "assignment-performance-analyzer", "accommodation-notifier", "weekly-announcements",
        "ta-grading-status", "course-restore", "module-scheduler", "rubric-library",
        "grade-audit-trail", "random-groups"} <= set(vote_feature._FEATURES)


def test_a_problem_report(monkeypatch):
    from __toolbox_version__ import __version__
    sent = {}
    monkeypatch.setattr(cb_report_bug.requests, "post", lambda url, **k: sent.update(url=url, **k) or _Reply())
    cb_report_bug._post_to_worker(cb_report_bug._ENDPOINT, cb_report_bug._bug_payload("bug: x", "y"))
    assert re.fullmatch(r"https://canvas-toolbox-bugs\.[a-z0-9]+\.workers\.dev/bug", sent["url"])
    assert cb_report_bug._COMMENT_ENDPOINT == cb_report_bug._ENDPOINT.removesuffix("/bug") + "/comment"
    assert set(json.loads(sent["data"])) == {"title", "body", "toolkit_version", "user_agent"}
    assert sent["headers"] == {"User-Agent": f"canvas-toolbox-bug-reporter/{__version__}",
                               "Content-Type": "application/json; charset=utf-8"}
