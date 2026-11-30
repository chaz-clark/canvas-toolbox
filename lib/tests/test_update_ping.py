"""Opt-in update pings (#571): asked once per computer, sent only on a yes, only when
a course folder's toolkit version changes, and only five fields."""
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _update_ping as up  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.delenv("CB_UPDATE_PINGS_OFF", raising=False)
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setattr(up, "CHOICE_FILE", h / ".canvas" / "update_pings.json")
    return h


@pytest.fixture
def course(tmp_path):
    c = tmp_path / "course"
    (c / ".git").mkdir(parents=True)
    return c


class Recorder:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __call__(self, req, timeout):
        if self.fail:
            raise OSError("no network")
        self.calls.append((req, timeout))

        class R:
            status = 204

            def __enter__(s):
                return s

            def __exit__(s, *a):
                return False
        return R()


def test_unasked_sends_nothing_and_says_to_ask(home, course):
    rec = Recorder()
    assert up.report_update(course, "2.21.0", "flat", opener=rec) == "unasked"
    assert rec.calls == []
    assert not up.CHOICE_FILE.exists()


def test_yes_makes_a_private_random_id(home):
    up.save_choice(True)
    data = json.loads(up.CHOICE_FILE.read_text())
    assert data["answer"] == "yes"
    assert len(data["computer_id"]) == 32 and int(data["computer_id"], 16) >= 0
    assert stat.S_IMODE(up.CHOICE_FILE.stat().st_mode) == 0o600


def test_no_deletes_the_id_and_sends_nothing(home, course):
    up.save_choice(True)
    up.save_choice(False)
    data = json.loads(up.CHOICE_FILE.read_text())
    assert data == {"answer": "no"}
    rec = Recorder()
    assert up.report_update(course, "2.21.0", "flat", opener=rec) == "off"
    assert rec.calls == []


def test_yes_sends_exactly_five_fields_once_per_version(home, course):
    up.save_choice(True)
    cid = json.loads(up.CHOICE_FILE.read_text())["computer_id"]
    rec = Recorder()
    assert up.report_update(course, "2.21.0", "nested", opener=rec) == "sent"
    req, timeout = rec.calls[0]
    assert timeout <= 3
    assert req.get_header("User-agent").startswith("canvas-toolbox-update/")
    body = json.loads(req.data)
    assert set(body) == {"computer_id", "from_version", "to_version", "os", "layout"}
    assert body["computer_id"] == cid
    assert body["from_version"] == "unknown"          # first update after the yes
    assert body["to_version"] == "2.21.0"
    assert body["layout"] == "nested"
    assert body["os"] in {"mac", "windows", "linux", "other"}
    # same version again: nothing sent
    assert up.report_update(course, "2.21.0", "nested", opener=rec) == "same-version"
    assert len(rec.calls) == 1
    # a real change: sent, with the old version
    assert up.report_update(course, "2.21.1", "nested", opener=rec) == "sent"
    assert json.loads(rec.calls[1][0].data)["from_version"] == "2.21.0"


def test_versions_seen_before_the_yes_count_as_the_old_version(home, course):
    """The version is remembered even before anyone answers, so the first ping after a
    yes carries a real old version, not 'unknown'."""
    up.report_update(course, "2.20.2", "flat", opener=Recorder())
    up.save_choice(True)
    rec = Recorder()
    up.report_update(course, "2.21.0", "flat", opener=rec)
    assert json.loads(rec.calls[0][0].data)["from_version"] == "2.20.2"


def test_a_failed_send_never_raises_and_is_retried(home, course):
    up.save_choice(True)
    assert up.report_update(course, "2.21.0", "flat", opener=Recorder(fail=True)) == "failed"
    rec = Recorder()
    assert up.report_update(course, "2.21.0", "flat", opener=rec) == "sent"


def test_a_folder_without_git_sends_nothing(home, tmp_path):
    up.save_choice(True)
    rec = Recorder()
    assert up.report_update(tmp_path, "2.21.0", "flat", opener=rec) == "no-git"
    assert rec.calls == []


def test_an_unreadable_choice_file_counts_as_unasked(home, course):
    up.CHOICE_FILE.parent.mkdir(parents=True)
    up.CHOICE_FILE.write_text("{not json")
    assert up.report_update(course, "2.21.0", "flat", opener=Recorder()) == "unasked"


def test_os_names_are_the_fixed_four():
    assert up.os_name("Darwin") == "mac"
    assert up.os_name("Windows") == "windows"
    assert up.os_name("Linux") == "linux"
    assert up.os_name("FreeBSD") == "other"


def test_status_lines_tell_the_agent_to_ask_in_plain_words():
    lines = "\n".join(up.status_lines("unasked", "lib/tools/"))
    assert "update pings: not asked yet" in lines
    assert "ask the instructor once" in lines.lower()
    assert "lib/tools/cb_update_pings.py --yes" in lines
    assert "No answer means no" in lines


def _cli(home, *args):
    return subprocess.run(
        [sys.executable, str(_TOOLS_DIR / "cb_update_pings.py"), *args],
        capture_output=True, text=True, env={**os.environ, "HOME": str(home),
                                              "USERPROFILE": str(home)})


def test_cli_yes_no_status(tmp_path):
    h = tmp_path / "h"
    h.mkdir()
    r = _cli(h, "--status")
    assert r.returncode == 0 and "not asked yet" in r.stdout
    r = _cli(h, "--yes")
    assert r.returncode == 0 and "on" in r.stdout
    assert json.loads((h / ".canvas" / "update_pings.json").read_text())["answer"] == "yes"
    r = _cli(h, "--no")
    assert r.returncode == 0 and "off" in r.stdout
    assert json.loads((h / ".canvas" / "update_pings.json").read_text()) == {"answer": "no"}


def test_version_of_reads_the_toolkit_pyproject(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "2.21.0"\n')
    assert up.version_of(tmp_path) == "2.21.0"
    assert up.version_of(tmp_path / "missing") == ""


def test_no_version_sends_nothing(home, course):
    up.save_choice(True)
    rec = Recorder()
    assert up.report_update(course, "", "flat", opener=rec) == "no-version"
    assert rec.calls == []


def test_nested_update_reports_the_ping_status_and_never_sends_unasked(tmp_path):
    """End to end: a nested course folder's update, with a fresh home (never asked),
    prints the ask and sends nothing; the version is remembered in .git/."""
    import shutil
    course = tmp_path / "course"
    toolkit = course / "canvas-toolbox"
    shutil.copytree(_TOOLS_DIR, toolkit / "lib" / "tools",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (toolkit / "pyproject.toml").write_text('[project]\nname = "canvas-toolbox"\nversion = "9.9.9"\n')
    subprocess.run(["git", "init", "-q", str(course)], check=True)
    h = tmp_path / "h"
    h.mkdir()
    r = subprocess.run(
        [sys.executable, "-S", str(toolkit / "lib" / "tools" / "cb_update.py"),
         "--apply", "--no-token-check"],
        cwd=course, capture_output=True, text=True,
        env={**{k: v for k, v in os.environ.items() if k != "CB_UPDATE_PINGS_OFF"},
             "HOME": str(h), "USERPROFILE": str(h), "CANVAS_COURSE_ID": "1"})
    assert r.returncode == 0, r.stderr
    assert "update pings: not asked yet" in r.stdout
    assert "canvas-toolbox/lib/tools/cb_update_pings.py --yes" in r.stdout
    assert (course / ".git" / "canvas-toolbox-version").read_text() == "9.9.9"
    assert not (h / ".canvas" / "update_pings.json").exists()


def test_the_off_switch_wins_over_a_yes(home, course, monkeypatch):
    up.save_choice(True)
    monkeypatch.setenv("CB_UPDATE_PINGS_OFF", "1")
    rec = Recorder()
    assert up.report_update(course, "2.21.0", "flat", opener=rec) == "off"
    assert rec.calls == []


def test_the_test_suite_runs_with_pings_off():
    assert os.environ.get("CB_UPDATE_PINGS_OFF") == "1"


def test_flat_update_step_asks_and_remembers_the_clone_version(home, tmp_path):
    """#571 review: the flat path (cb_flatten) had no test. Its ping step reads the
    version from the hidden clone, labels it flat, and uses the flat tool path."""
    import cb_flatten as cf
    root = tmp_path / "flatcourse"
    (root / ".git").mkdir(parents=True)
    clone = root / cf.CLONE_DIR
    clone.mkdir()
    (clone / "pyproject.toml").write_text('[project]\nname = "canvas-toolbox"\nversion = "3.4.5"\n')
    out = "\n".join(cf.update_ping_lines(root, clone))
    assert "update pings: not asked yet" in out
    assert "uv run python lib/tools/cb_update_pings.py --yes" in out
    assert (root / ".git" / "canvas-toolbox-version").read_text() == "3.4.5"


def test_the_ask_names_every_field_that_is_sent():
    ask = "\n".join(up.status_lines("unasked", "lib/tools/"))
    for piece in ("old and new toolkit version", "Mac/Windows/Linux",
                  "how the toolkit is installed", "random number for this computer",
                  "every course folder on this computer"):
        assert piece in ask, piece
