"""Tests: every install and toolkit update sets up the grading area (#653).

Before grading, an instructor had to run a separate setup step to get the grading
area (`grading/`)
and its own .gitignore. Now the installer (cb_init), the flat-layout install and
update (cb_flatten) and the nested update (cb_update) all make sure it's there.
An existing grading/.gitignore is never touched; no roster or name file is made.
"""
import subprocess
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _grading_area as gf  # noqa: E402


def test_a_new_course_folder_gets_grading_with_its_gitignore(tmp_path):
    assert gf.ensure_grading_area(tmp_path, apply=True) == "created"
    assert (tmp_path / "grading" / ".gitignore").read_text() == gf.GRADING_GITIGNORE
    assert list((tmp_path / "grading").iterdir()) == [tmp_path / "grading" / ".gitignore"]


def test_an_existing_grading_area_without_one_gets_it(tmp_path):
    (tmp_path / "grading" / "lab1").mkdir(parents=True)
    assert gf.ensure_grading_area(tmp_path, apply=True) == "added .gitignore"
    assert (tmp_path / "grading" / ".gitignore").is_file()


def test_an_existing_gitignore_is_never_touched(tmp_path):
    (tmp_path / "grading").mkdir()
    selective = "submissions_raw/\n.keymap.json\n"
    (tmp_path / "grading" / ".gitignore").write_text(selective)
    assert gf.ensure_grading_area(tmp_path, apply=True) == "selective"  # not called ready
    assert (tmp_path / "grading" / ".gitignore").read_text() == selective
    (tmp_path / "grading" / ".gitignore").write_text(gf.GRADING_GITIGNORE)
    assert gf.ensure_grading_area(tmp_path, apply=True) == "present"


def test_a_preview_writes_nothing(tmp_path):
    assert gf.ensure_grading_area(tmp_path, apply=False) == "would-create"
    assert not (tmp_path / "grading").exists()
    (tmp_path / "grading").mkdir()
    assert gf.ensure_grading_area(tmp_path, apply=False) == "would-add .gitignore"
    assert not (tmp_path / "grading" / ".gitignore").exists()


def test_git_shows_nothing_from_grading_but_its_gitignore_and_the_voicing_profile(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    gf.ensure_grading_area(tmp_path, apply=True)
    g = tmp_path / "grading"
    (g / "lab1").mkdir()
    (g / "lab1" / ".review.csv").write_text("x")
    (g / "notes.md").write_text("x")
    (g / "FEEDBACK_VOICE.md").write_text("voice")
    out = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=tmp_path,
                         capture_output=True, text=True, check=True).stdout
    assert sorted(line[3:] for line in out.splitlines()) == [
        "grading/.gitignore", "grading/FEEDBACK_VOICE.md"]


def test_grading_setup_writes_the_same_file(tmp_path):
    from build_deid_master import ensure_grading_gitignore
    ensure_grading_gitignore(tmp_path / "grading")
    assert (tmp_path / "grading" / ".gitignore").read_text() == gf.GRADING_GITIGNORE


@pytest.mark.parametrize("status,words", [
    ("created", "created; nothing in it goes into git"), ("present", "ready"),
    ("selective", "keeps out only the files it lists"), ("would-create", "would create")])
def test_the_update_says_it_in_one_plain_line(status, words):
    line = gf.describe(status)
    assert line.startswith("grading area: ") and words in line and "\n" not in line


@pytest.mark.parametrize("tool", ["cb_init.py", "cb_flatten.py", "cb_update.py"])
def test_every_install_and_update_path_calls_it(tool):
    src = (_TOOLS_DIR / tool).read_text(encoding="utf-8")
    assert "ensure_grading_area(" in src


def test_cb_init_makes_it_and_skips_the_toolkits_own_repo(tmp_path, capsys):
    import cb_init
    assert cb_init.step_10_gitignore(course_root=tmp_path, is_subdir=False, mode="adopter",
                                     check_only=False)
    assert (tmp_path / "grading" / ".gitignore").is_file()
    assert "grading area: created" in capsys.readouterr().out
    other = tmp_path / "toolkit"
    other.mkdir()
    cb_init.step_10_gitignore(course_root=other, is_subdir=False, mode="maintainer",
                              check_only=False)
    assert not (other / "grading").exists()


def test_the_helper_needs_only_the_standard_library():
    src = (_TOOLS_DIR / "_grading_area.py").read_text(encoding="utf-8")
    imports = [ln for ln in src.splitlines() if ln.startswith(("import ", "from "))]
    assert imports == ["from __future__ import annotations", "from pathlib import Path"]


def test_a_second_cb_init_still_installs_the_guardian_hook(tmp_path, monkeypatch):
    import cb_init
    calls = []
    monkeypatch.setattr(cb_init, "_install_guardian_hook", lambda **k: calls.append(k))
    target = tmp_path / ".claude" / "commands"
    target.mkdir(parents=True)
    for f in ("sync.md", "audit.md", "quality-check.md", "blueprint-sync.md",
              "validate-blueprint.md", "module-settings.md", "tools.md"):
        (target / f).write_text("x")
    assert cb_init.step_14_slash_commands(course_root=tmp_path, check_only=False)
    assert calls == [{"course_root": tmp_path, "check_only": False}]


# --- #659: tighten a selective grading/.gitignore on the instructor's yes ----------

SELECTIVE = (Path(__file__).resolve().parent.parent.parent / "scaffold" / "grading" / ".gitignore")


def _course(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "grading").mkdir()
    (tmp_path / "grading" / ".gitignore").write_text(SELECTIVE.read_text())
    return tmp_path


def _visible(root):
    out = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=root,
                         capture_output=True, text=True, check=True).stdout
    return sorted(line[3:] for line in out.splitlines())


def test_tightening_hides_a_new_name_bearing_file_the_selective_one_let_through(tmp_path):
    root = _course(tmp_path)
    (root / "grading" / "lab1").mkdir()
    (root / "grading" / "lab1" / "roster_notes.txt").write_text("x")  # not on the template's list
    assert "grading/lab1/roster_notes.txt" in _visible(root)
    assert gf.tighten_grading_gitignore(root, apply=True) == "tightened"
    assert "grading/lab1/roster_notes.txt" not in _visible(root)


def test_the_instructors_own_files_still_go_into_git(tmp_path):
    root = _course(tmp_path)
    gf.tighten_grading_gitignore(root, apply=True)
    for rel in ("lab2/RUBRIC.md", "lab2/assignment_spec.md", "lab2/template/start.ipynb",
                "FEEDBACK_VOICE.md", "answer_keys/README.md"):
        p = root / "grading" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
    (root / "grading" / "lab2" / "feedback").mkdir()
    (root / "grading" / "lab2" / "feedback" / "KC-1.md").write_text("x")
    (root / "grading" / "answer_keys" / "lab2").mkdir()
    (root / "grading" / "answer_keys" / "lab2" / "key.py").write_text("x")
    vis = _visible(root)
    for rel in ("lab2/RUBRIC.md", "lab2/assignment_spec.md", "lab2/template/start.ipynb",
                "FEEDBACK_VOICE.md", "answer_keys/README.md"):
        assert f"grading/{rel}" in vis
    assert "grading/lab2/feedback/KC-1.md" not in vis
    assert "grading/answer_keys/lab2/key.py" not in vis


def test_the_courses_own_lines_are_kept_after_the_new_ones(tmp_path):
    root = _course(tmp_path)
    before = (root / "grading" / ".gitignore").read_text()
    gf.tighten_grading_gitignore(root, apply=True)
    after = (root / "grading" / ".gitignore").read_text()
    assert after.startswith(gf.TIGHTEN_HEAD) and after.endswith(before)
    assert gf.ensure_grading_area(root, apply=False) == "present"


def test_tightening_only_on_a_selective_one_and_a_preview_writes_nothing(tmp_path):
    root = _course(tmp_path)
    before = (root / "grading" / ".gitignore").read_text()
    assert gf.tighten_grading_gitignore(root, apply=False) == "would-tighten"
    assert (root / "grading" / ".gitignore").read_text() == before
    other = tmp_path / "other"
    other.mkdir()
    gf.ensure_grading_area(other, apply=True)
    assert gf.tighten_grading_gitignore(other, apply=True) == "not-selective"


@pytest.mark.parametrize("tool", ["cb_flatten.py", "cb_update.py"])
def test_the_updates_ask_first_and_tighten_only_with_the_flag(tool):
    src = (_TOOLS_DIR / tool).read_text(encoding="utf-8")
    assert '"--tighten-grading"' in src
    assert 'if ga == "selective" and args.tighten_grading:' in src
    assert "SELECTIVE_ASK" in src
