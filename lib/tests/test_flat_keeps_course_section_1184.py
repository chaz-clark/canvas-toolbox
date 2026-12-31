"""#1184: an update of a flat course folder keeps the course's own section of AGENTS.md word
for word, as the nested layout does, and puts back one an earlier update left out."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import cb_flatten as cf  # noqa: E402
from merge_cleanup import COURSE_END, COURSE_MARKER  # noqa: E402

OLD = "# Fake toolkit rules\nOLD RULE\nSECOND RULE\n"
NEW = "# Fake toolkit rules\nNEW RULE\nSECOND RULE\n"
SECTION = "## Fake course 1184\n\n  Labs are due Saturdays (fake).\n\n---\nKept, spacing and all.  \n"
AFTER = "A note an AI added below the end (fake).\n"
COURSE_FILE = f"{OLD}\n{COURSE_MARKER}\n\n{SECTION}\n{COURSE_END}\n"


@pytest.fixture
def course(tmp_path):
    """A flat course folder: the hidden toolkit copy's rules went from OLD to NEW."""
    clone = tmp_path / cf.CLONE_DIR
    clone.mkdir()
    git = ["git", "-C", str(clone), "-c", "user.email=t@example.invalid", "-c", "user.name=t"]
    subprocess.run([*git, "init", "-q"], check=True)
    for text in (OLD, NEW):
        (clone / "AGENTS.md").write_text(text, encoding="utf-8")
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", "rules"], check=True)
    (tmp_path / "AGENTS.md").write_text(COURSE_FILE, encoding="utf-8")
    return tmp_path


def _step(root, apply=True):
    return cf.apply_agents_md_step(root, root / cf.CLONE_DIR, apply)


def _now(root):
    return (root / "AGENTS.md").read_text(encoding="utf-8")


def _files(root):
    return sorted(p.name for p in root.glob("AGENTS*"))


def test_the_section_is_kept_word_for_word(course):
    assert _step(course, apply=False) == "would-refresh" and _now(course) == COURSE_FILE
    assert _step(course) == "refreshed"
    assert _now(course) == COURSE_FILE.replace(OLD, NEW) and _files(course) == ["AGENTS.md"]
    assert _step(course) == "up-to-date"
    assert cf.verify_agents_md(course, course / cf.CLONE_DIR)[0]


def test_text_below_the_end_marker_is_kept(course):
    (course / "AGENTS.md").write_text(COURSE_FILE + AFTER, encoding="utf-8")
    assert _step(course) == "refreshed" and AFTER.strip() in _now(course)


EDITS = {"added": OLD + "A LINE THE COURSE ADDED (fake)\n", "deleted": OLD.replace("SECOND RULE\n", ""),
         "moved": "# Fake toolkit rules\nSECOND RULE\nOLD RULE\n", "from another version": OLD + "NEW RULE\n"}


@pytest.mark.parametrize("edit", EDITS)
def test_a_changed_toolkit_part_is_saved(course, edit):
    edited = COURSE_FILE.replace(OLD, EDITS[edit])
    (course / "AGENTS.md").write_text(edited, encoding="utf-8")
    assert _step(course) == "refreshed-edits-saved"
    assert _now(course) == COURSE_FILE.replace(OLD, NEW)
    assert (course / "AGENTS.before-update.md").read_text(encoding="utf-8") == edited


def test_a_history_that_cant_be_read_saves_the_old_file(course):
    shutil.rmtree(course / cf.CLONE_DIR / ".git")
    assert _step(course) == "refreshed-edits-saved" and SECTION in _now(course)


def test_a_full_disk_leaves_the_old_file(course, monkeypatch):
    def full(self, text, **kwargs):
        with open(self, "w", encoding="utf-8"):
            raise OSError("disk full (fake)")
    monkeypatch.setattr(Path, "write_text", full)
    with pytest.raises(OSError):
        _step(course)
    assert _now(course) == COURSE_FILE


def _left_out(course, now=OLD, backup=COURSE_FILE):
    (course / "AGENTS.md").write_text(now, encoding="utf-8")
    (course / "AGENTS.merge.md").write_text(backup, encoding="utf-8")


@pytest.mark.parametrize("now", [OLD, NEW])
def test_a_section_an_earlier_update_left_out_is_put_back(course, now):
    _left_out(course, now)
    assert _step(course, apply=False) == "would-restore" and _now(course) == now
    assert _step(course) == "restored"
    assert _now(course) == COURSE_FILE.replace(OLD, NEW) and _files(course) == ["AGENTS.md"]


@pytest.mark.parametrize("edit", EDITS)
def test_the_backup_stays_while_it_has_something_more(course, edit):
    _left_out(course, backup=COURSE_FILE.replace(OLD, EDITS[edit]))
    assert _step(course) == "restored-edits-saved"
    assert SECTION in _now(course) and _files(course) == ["AGENTS.md", "AGENTS.merge.md"]
    assert _step(course) == "merge-pending"


def test_a_backup_that_isnt_plain_text_is_left_alone(course):
    _left_out(course)
    (course / "AGENTS.merge.md").write_bytes(b"\xff\xfe caf\xe9")
    assert _step(course) == "merge-pending" and _now(course) == OLD


def test_a_merge_someone_started_is_left_alone(course):
    for now in (OLD.replace("SECOND RULE\n", ""), NEW + "Labs moved to Mondays (fake).\n", f"{NEW}\n{COURSE_MARKER}\n\nNewer (fake).\n{COURSE_END}\n"):
        _left_out(course, now)
        assert _step(course) == "merge-pending" and _now(course) == now


def test_moving_from_the_nested_layout_still_makes_its_backup(course):
    (course / "canvas-toolbox").mkdir()
    assert _step(course) == "merge-needed"
    assert (course / "AGENTS.merge.md").read_text(encoding="utf-8") == COURSE_FILE


def test_every_result_is_said_in_words(course, capsys):
    cf.report_agents_md_step(course, course / cf.CLONE_DIR, True)
    assert "kept word for word" in capsys.readouterr().out
    assert set(cf._SECTION_KEPT) == {"would-refresh", "refreshed", "refreshed-edits-saved",
                                     "would-restore", "restored", "restored-edits-saved"}
