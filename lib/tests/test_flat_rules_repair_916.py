"""#916: a flat course folder's first update from before 2.30.13 wrote the toolkit's
full AGENTS.md (toolkit-only sections kept, no course section), because the update
ran the course's old cb_flatten in-process after copying the new one over it.

  repair     the next update rebuilds AGENTS.md as the course copy plus the course's
             own section from AGENTS.merge.md, and merge_cleanup's check decides.
  new code   when an update replaces cb_flatten.py, the rules step runs from the new
             file in a new process, so a change to the merge takes effect at once.
"""
import shutil
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import cb_flatten as cf  # noqa: E402
from merge_cleanup import COURSE_END, COURSE_MARKER  # noqa: E402

TOOLKIT = ("# Fake toolkit rules\nRULE ONE\n"
           "<!-- canvas-toolbox:toolkit-only (maintainers) -->\nGRILL THEN SPEC\n"
           "<!-- /canvas-toolbox:toolkit-only -->\nRULE TWO\n")
COURSE_COPY = "# Fake toolkit rules\nRULE ONE\nRULE TWO\n"
OLD_COURSE_FILE = (f"# Fake toolkit rules (old)\nOLD RULE\n\n{COURSE_MARKER}\n\n"
                   f"## Fake course 916\nLabs are due Saturdays (fake).\n{COURSE_END}\n")


def _stuck(root: Path, backup: str = OLD_COURSE_FILE) -> Path:
    """What the old in-process merge left: the full toolkit file, the course's in the
    backup."""
    clone = root / cf.CLONE_DIR
    clone.mkdir(parents=True)
    (clone / "AGENTS.md").write_text(TOOLKIT, encoding="utf-8")
    (root / "AGENTS.md").write_text(TOOLKIT, encoding="utf-8")
    (root / "AGENTS.merge.md").write_text(backup, encoding="utf-8")
    return clone


def test_a_stuck_course_is_repaired_with_its_own_section_and_checked(tmp_path, capsys):
    clone = _stuck(tmp_path)
    assert cf.plan_agents_md_merge(tmp_path, clone) == "repair-needed"
    assert cf.apply_agents_md_step(tmp_path, clone, apply=False) == "would-repair-needed"
    assert (tmp_path / "AGENTS.md").read_text() == TOOLKIT  # a preview writes nothing
    assert cf.apply_agents_md_step(tmp_path, clone, apply=True) == "repaired-and-checked"
    written = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert written.startswith(COURSE_COPY) and "GRILL THEN SPEC" not in written
    assert "Labs are due Saturdays (fake)." in written and "OLD RULE" not in written
    assert not (tmp_path / "AGENTS.merge.md").exists()  # merge_cleanup passed
    assert cf.verify_agents_md(tmp_path, clone)[0]
    assert cf.plan_agents_md_merge(tmp_path, clone) == "up-to-date"


def test_with_no_course_section_the_merge_stays_for_the_merge_skill(tmp_path):
    clone = _stuck(tmp_path, backup="# Fake toolkit rules (old)\nA NOTE THE COURSE ADDED\n")
    assert cf.apply_agents_md_step(tmp_path, clone, apply=True) == "repaired"
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == COURSE_COPY
    assert (tmp_path / "AGENTS.merge.md").exists()
    assert cf.plan_agents_md_merge(tmp_path, clone) == "merge-pending"


def test_an_ordinary_pending_merge_is_left_for_the_merge_skill(tmp_path):
    clone = _stuck(tmp_path)
    (tmp_path / "AGENTS.md").write_text(COURSE_COPY, encoding="utf-8")
    assert cf.apply_agents_md_step(tmp_path, clone, apply=True) == "merge-pending"
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == COURSE_COPY


def test_an_update_from_old_code_runs_the_rules_step_from_the_new_file(tmp_path, monkeypatch):
    """The course's toolkit files are this toolkit's; the running updater is "older"
    (its starting bytes differ), so the rules step runs from the copied file."""
    clone = _stuck(tmp_path)
    shutil.copytree(_TOOLS_DIR, tmp_path / "lib" / "tools",
                    ignore=shutil.ignore_patterns("__pycache__"))
    assert not cf.own_file_replaced(tmp_path)  # same code: nothing to hand off
    monkeypatch.setattr(cf, "_STARTED_AS", b"# an older cb_flatten\n")
    assert cf.own_file_replaced(tmp_path)
    assert cf.rules_step_in_new_process(tmp_path) == 0
    written = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert written.startswith(COURSE_COPY) and "Labs are due Saturdays (fake)." in written
    assert not (tmp_path / "AGENTS.merge.md").exists()
    assert clone.is_dir()
