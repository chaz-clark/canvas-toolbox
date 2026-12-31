"""#916: a flat course folder's first update from before 2.30.13 wrote the toolkit's
full AGENTS.md (toolkit-only sections kept, no course section), because the update
ran the course's old cb_flatten in-process after copying the new one over it.

  repair     the next update replaces the toolkit half with the course copy, keeping
             the course's own section; the backup stays, so the merge skill still
             curates and merge_cleanup still decides. A course stuck on code from
             2.30.13-2.42.21 (no repair in its updater) is repaired by merge_cleanup,
             which runs from the newly copied files.
  new code   when an update replaces cb_flatten.py, the rules step runs from the new
             file in a new process, so a change to the merge takes effect at once.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import cb_flatten as cf  # noqa: E402
import merge_cleanup as mc  # noqa: E402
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


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_a_stuck_course_gets_the_course_copy_and_keeps_its_section(tmp_path):
    clone = _stuck(tmp_path)
    assert cf.plan_agents_md_merge(tmp_path, clone) == "repair-needed"
    assert cf.apply_agents_md_step(tmp_path, clone, apply=False) == "would-repair-needed"
    assert _read(tmp_path / "AGENTS.md") == TOOLKIT  # a preview writes nothing
    assert cf.apply_agents_md_step(tmp_path, clone, apply=True) == "repaired"
    written = _read(tmp_path / "AGENTS.md")
    assert written.startswith(COURSE_COPY) and "GRILL THEN SPEC" not in written
    assert "Labs are due Saturdays (fake)." in written and "OLD RULE" not in written
    assert cf.verify_agents_md(tmp_path, clone)[0]
    # The merge stays pending: the merge skill curates, merge_cleanup decides.
    assert _read(tmp_path / "AGENTS.merge.md") == OLD_COURSE_FILE
    assert cf.plan_agents_md_merge(tmp_path, clone) == "merge-pending"


def test_a_section_written_since_the_bad_update_is_kept_over_the_backups(tmp_path):
    clone = _stuck(tmp_path)
    newer = "## Fake course 916\nQuizzes open Mondays (fake, added since).\n"
    (tmp_path / "AGENTS.md").write_text(
        f"{TOOLKIT}\n{COURSE_MARKER}\n\n{newer}{COURSE_END}\n", encoding="utf-8")
    assert cf.apply_agents_md_step(tmp_path, clone, apply=True) == "repaired"
    written = _read(tmp_path / "AGENTS.md")
    assert written.startswith(COURSE_COPY) and "Quizzes open Mondays" in written
    assert "Labs are due Saturdays" not in written  # still in the backup, for the merge


def test_with_no_course_section_anywhere_it_gets_the_course_copy(tmp_path):
    clone = _stuck(tmp_path, backup="# Fake toolkit rules (old)\nA NOTE THE COURSE ADDED\n")
    assert cf.apply_agents_md_step(tmp_path, clone, apply=True) == "repaired"
    assert _read(tmp_path / "AGENTS.md") == COURSE_COPY
    assert (tmp_path / "AGENTS.merge.md").exists()


def test_an_ordinary_pending_merge_is_left_for_the_merge_skill(tmp_path):
    clone = _stuck(tmp_path, backup="# Fake rules, no section marked\nA NOTE THE COURSE ADDED\n")
    (tmp_path / "AGENTS.md").write_text(COURSE_COPY, encoding="utf-8")
    assert cf.apply_agents_md_step(tmp_path, clone, apply=True) == "merge-pending"
    assert _read(tmp_path / "AGENTS.md") == COURSE_COPY


def test_merge_cleanup_repairs_a_course_stuck_on_code_without_the_repair(tmp_path):
    """A course stuck on 2.30.13-2.42.21 code: its next update says merge-pending and
    tells the agent to run merge_cleanup, which is the newly copied one."""
    clone = _stuck(tmp_path)
    run = [sys.executable, str(_TOOLS_DIR / "merge_cleanup.py"), "--course-root",
           str(tmp_path), "--source", str(clone / "AGENTS.md")]
    checked = subprocess.run([*run, "--check"], capture_output=True, text=True)
    assert checked.returncode == 2 and _read(tmp_path / "AGENTS.md") == TOOLKIT
    done = subprocess.run(run, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    written = _read(tmp_path / "AGENTS.md")
    assert written.startswith(COURSE_COPY) and "Labs are due Saturdays (fake)." in written
    assert "2.30.13" in done.stdout and not (tmp_path / "AGENTS.merge.md").exists()
    assert mc.repaired(written, COURSE_COPY, None) is None


def _flat_course_stuck_with_a_fake_toolkit(tmp_path: Path, monkeypatch) -> Path:
    """A stuck flat course folder whose hidden clone is a fake toolkit carrying this
    toolkit's lib/tools; the running updater is "older" than the one it copies."""
    src = tmp_path / "upstream"
    shutil.copytree(_TOOLS_DIR, src / "lib" / "tools",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (src / "AGENTS.md").write_text(TOOLKIT, encoding="utf-8")
    (src / "pyproject.toml").write_text("[project]\nname = 'fake-toolkit'\n", encoding="utf-8")
    (src / "distribution").mkdir()
    (src / "distribution" / "manifest.yaml").write_text(
        "schema_version: 1\nversion: \"2.0.0\"\npackages: []\nentries:\n"
        "  - path: lib/tools\n    kind: tree\n    install: copy\n", encoding="utf-8")
    git = ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t"]
    subprocess.run(["git", "init", "-q"], cwd=src, check=True)
    subprocess.run(["git", "add", "-A"], cwd=src, check=True)
    subprocess.run([*git, "commit", "-qm", "fake toolkit"], cwd=src, check=True)
    root = tmp_path / "course"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "clone", "-q", str(src), str(root / cf.CLONE_DIR)], check=True)
    (root / "AGENTS.md").write_text(TOOLKIT, encoding="utf-8")
    (root / "AGENTS.merge.md").write_text(OLD_COURSE_FILE, encoding="utf-8")
    monkeypatch.setattr(cf, "_STARTED_AS", b"# an older cb_flatten\n")
    monkeypatch.setattr(cf, "canvas_smoke_test", lambda root: (True, "skipped (test)"))
    monkeypatch.setattr(cf, "apply_agents_md_step",
                        lambda *a: pytest.fail("the old code wrote AGENTS.md"))
    monkeypatch.setenv("CB_UPDATE_PINGS_OFF", "1")
    monkeypatch.chdir(root)
    monkeypatch.setattr(sys, "argv", ["cb_flatten.py", "--apply"])
    return root


def test_an_update_from_older_code_hands_the_rules_step_to_the_new_file(
        tmp_path, monkeypatch, capsys):
    """A whole update: the rules step and its check run from the copied file, in a
    new process, and their result counts."""
    root = _flat_course_stuck_with_a_fake_toolkit(tmp_path, monkeypatch)
    handed = []
    real = cf.rules_step_in_new_process
    monkeypatch.setattr(cf, "rules_step_in_new_process",
                        lambda r: handed.append(r) or real(r))
    cf.main()
    out = capsys.readouterr().out
    assert handed == [root]
    written = _read(root / "AGENTS.md")
    assert written.startswith(COURSE_COPY) and "Labs are due Saturdays (fake)." in written
    assert "written and checked by the toolkit version just installed" in out


def test_a_failed_rules_step_in_the_new_process_fails_the_update(tmp_path, monkeypatch, capsys):
    _flat_course_stuck_with_a_fake_toolkit(tmp_path, monkeypatch)
    monkeypatch.setattr(cf, "rules_step_in_new_process", lambda r: 1)
    assert cf.main() == 2
    captured = capsys.readouterr()
    assert "couldn't write or check it" in captured.out
    assert "weren't written and checked" in captured.err
