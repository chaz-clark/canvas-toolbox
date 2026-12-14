"""Tests — every update says what's new since the course folder's last update (#845)."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib" / "tools"))
import _whats_new as w  # noqa: E402

TEXT = (ROOT / w.FILE).read_text(encoding="utf-8")
VERSION = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)


def test_the_current_version_has_an_entry():
    """A version bump adds its entry to docs/WHATS_NEW.md in the same PR."""
    assert tuple(map(int, VERSION.split("."))) in [v for v, _ in w.entries(TEXT)], (
        f"docs/WHATS_NEW.md has no '## {VERSION}' entry: add what an instructor would "
        "notice in this version (or 'Plus 1 fix.').")


def test_fixes_are_counted_once_at_the_end(tmp_path):
    text = "## 1.2.0\n- Plus 2 fixes.\n\n## 1.1.0\n- Plus 1 behind-the-scenes change.\n"
    assert w.lines(_toolkit(tmp_path, text), "1.0.0", "1.2.0") == [
        "What's new since v1.0.0 (tell the instructor in plain words):",
        "  Plus 3 smaller fixes and changes."]


def test_entries_are_newest_first_once_each_and_never_empty():
    versions = [v for v, _ in w.entries(TEXT)]
    assert versions == sorted(set(versions), reverse=True)
    assert all(body.startswith("- ") for _, body in w.entries(TEXT))
    # A "Plus …" line the counter can't read would print as a listed item.
    plus = [ln for _, body in w.entries(TEXT) for ln in body.splitlines() if "Plus " in ln]
    assert all(w._COUNTED.match(ln.strip()) for ln in plus), plus


def _toolkit(tmp_path, text):
    (tmp_path / "docs").mkdir()
    (tmp_path / w.FILE).write_text(text, encoding="utf-8")
    return tmp_path


SAMPLE = ("# What's new\n\n## 2.3.0\n- Third thing.\n\n## 2.2.1\n- Plus 1 fix.\n\n"
          "## 2.2.0\n- Second thing.\n\n## 2.1.0\n- First thing.\n")


def test_an_update_lists_every_entry_since_the_last_version(tmp_path):
    out = w.lines(_toolkit(tmp_path, SAMPLE), "2.1.0", "2.3.0")
    assert out[0].startswith("What's new since v2.1.0")
    assert [ln.strip() for ln in out[1:]] == [
        "v2.3.0", "- Third thing.", "v2.2.0", "- Second thing.", "Plus 1 smaller fix or change."]


def test_nothing_newer_than_the_new_version_is_listed(tmp_path):
    out = "\n".join(w.lines(_toolkit(tmp_path, SAMPLE), "2.1.0", "2.2.0"))
    assert "Second thing" in out and "Third thing" not in out and "First thing" not in out


def test_no_version_change_prints_nothing(tmp_path):
    assert w.lines(_toolkit(tmp_path, SAMPLE), "2.3.0", "2.3.0") == []


def test_an_unknown_last_version_prints_only_the_newest_entry(tmp_path):
    out = w.lines(_toolkit(tmp_path, SAMPLE), "", "2.3.0")
    assert out[0] == "What's new in v2.3.0 (tell the instructor in plain words):"
    assert "Third thing" in "\n".join(out) and "Second thing" not in "\n".join(out)


def test_a_missing_file_prints_nothing(tmp_path):
    assert w.lines(tmp_path, "2.1.0", "2.3.0") == []


def test_a_folder_on_2_30_6_hears_everything_from_2_31_0(tmp_path):
    out = w.lines(ROOT, "2.30.6", VERSION)
    body = "\n".join(out[1:])
    assert out[0].startswith("What's new since v2.30.6")
    now = tuple(map(int, VERSION.split(".")))
    newest_listed = max(v for v, text in w.entries(TEXT) if v <= now and not all(
        w._COUNTED.match(ln.strip()) for ln in text.splitlines() if ln.strip()))
    assert "v2.32.0" in body and f"v{'.'.join(map(str, newest_listed))}" in body
    assert "v2.30.6" not in body
    assert body.splitlines()[-1].strip().startswith("Plus ")  # the fixes, counted once


def test_the_last_version_comes_from_the_marker_then_the_copy_stamp(tmp_path):
    (tmp_path / "AGENTS.md").write_text(
        "rules\n<!-- canvas-toolbox:copy v2.30.6 (updates rewrite everything above) -->\n",
        encoding="utf-8")
    assert w.last_seen(tmp_path) == ""  # flat: no stamp
    assert w.last_seen(tmp_path, use_stamp=True) == "2.30.6"
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / w.MARKER_NAME).write_text("2.34.0\n", encoding="utf-8")
    assert w.last_seen(tmp_path, use_stamp=True) == "2.34.0"


def test_a_failed_ping_does_not_repeat_the_list(tmp_path):
    """A failed ping leaves its marker on the old version, to retry; the list doesn't
    come back (#845 review)."""
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / w.MARKER_NAME).write_text("2.1.0", encoding="utf-8")
    (tmp_path / "tk").mkdir()
    toolkit = _toolkit(tmp_path / "tk", SAMPLE)
    assert w.lines(toolkit, w.last_seen(tmp_path), "2.3.0")  # the first toolkit update
    w.mark_shown(tmp_path, "2.3.0")
    assert w.lines(toolkit, w.last_seen(tmp_path), "2.3.0") == []  # ping still on 2.1.0


def test_marking_shown_without_git_never_raises(tmp_path):
    w.mark_shown(tmp_path, "2.3.0")
    w.mark_shown(tmp_path / "missing", "2.3.0")
    assert w.last_seen(tmp_path) == ""


def test_an_unreadable_rules_file_never_stops_an_update(tmp_path):
    (tmp_path / "AGENTS.md").write_bytes(b"\xff\xfe not utf-8")
    assert w.last_seen(tmp_path, use_stamp=True) == ""


def test_the_marker_is_the_one_the_update_pings_keep():
    import _update_ping
    assert w.MARKER_NAME == _update_ping.MARKER_NAME
