"""cb_snapshot — zip layout, local-only exclusion, self-ignoring output dir."""
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import cb_snapshot  # noqa: E402

NOW = datetime(2026, 11, 16, 12, 0, 0, tzinfo=timezone.utc)


def _course(tmp_path):
    (tmp_path / "course" / "pages").mkdir(parents=True)
    (tmp_path / "course" / "pages" / "intro.md").write_text("hi")
    (tmp_path / "course" / "grading").mkdir()
    (tmp_path / "course" / "grading" / ".deid_master.csv").write_text("S-1,900003,Fake Name\n")
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "local_only.txt").write_text(r"secret_roster\.csv" + "\n")
    (tmp_path / "course" / "secret_roster.csv").write_text("x")
    imscc = tmp_path / "x.imscc"
    imscc.write_bytes(b"PK-fake")
    return imscc


def test_zip_layout_and_local_only_exclusion(tmp_path):
    imscc = _course(tmp_path)
    out = cb_snapshot.build_snapshot("123", imscc, tmp_path / "course",
                                     tmp_path / "snapshots", tmp_path, NOW)
    assert out.name == "course-123-2026-11-16-120000.zip"
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        meta = json.loads(z.read("SNAPSHOT.json"))
    assert names == {"SNAPSHOT.json", "canvas/course.imscc", "local/course/pages/intro.md"}
    assert meta["local_files"] == 1
    assert meta["local_files_skipped_local_only"] == 2  # built-in + course-listed


def test_output_dir_ignores_itself(tmp_path):
    imscc = _course(tmp_path)
    cb_snapshot.build_snapshot("123", imscc, None, tmp_path / "snapshots", tmp_path, NOW)
    assert (tmp_path / "snapshots" / ".gitignore").read_text() == "*\n"


def test_canvas_only(tmp_path):
    imscc = _course(tmp_path)
    out = cb_snapshot.build_snapshot("123", imscc, None, tmp_path / "s", tmp_path, NOW)
    with zipfile.ZipFile(out) as z:
        assert set(z.namelist()) == {"SNAPSHOT.json", "canvas/course.imscc"}


def test_old_pattern_file_still_read(tmp_path):
    """A course that still has only .claude/ferpa_zone2.txt keeps its own patterns."""
    imscc = _course(tmp_path)
    (tmp_path / ".claude" / "local_only.txt").rename(tmp_path / ".claude" / "ferpa_zone2.txt")
    out = cb_snapshot.build_snapshot("123", imscc, tmp_path / "course",
                                     tmp_path / "snapshots", tmp_path, NOW)
    with zipfile.ZipFile(out) as z:
        assert "local/course/secret_roster.csv" not in z.namelist()


def test_raw_submissions_at_the_course_root_pattern_still_applies(tmp_path):
    """The built-in `/submissions_raw/` pattern is anchored by a slash; a path
    checked relative to the course root must still match it."""
    _course(tmp_path)
    raw = tmp_path / "course" / "submissions_raw"
    raw.mkdir()
    (raw / "a.txt").write_text("x")
    keep, _ = cb_snapshot.collect_local_files(tmp_path / "course", tmp_path / "course")
    assert raw / "a.txt" not in keep


def test_output_outside_the_course_folder_gets_no_gitignore(tmp_path):
    """A folder the instructor chose elsewhere (~/Backups) isn't written into
    beyond the zip itself."""
    imscc = _course(tmp_path / "c")
    elsewhere = tmp_path / "Backups"
    cb_snapshot.build_snapshot("123", imscc, None, elsewhere, tmp_path / "c", NOW)
    assert not (elsewhere / ".gitignore").exists()


def test_snapshot_folder_is_always_course(tmp_path, monkeypatch):
    """No --local-dir: the snapshot holds course/ only, never the whole folder."""
    monkeypatch.setattr(sys, "argv", ["cb_snapshot.py", "--local-dir", "."])
    import pytest
    with pytest.raises(SystemExit):
        cb_snapshot.main()


def test_version_flag(monkeypatch, capsys):
    import pytest
    monkeypatch.setattr(sys, "argv", ["cb_snapshot.py", "--version"])
    with pytest.raises(SystemExit) as e:
        cb_snapshot.main()
    assert e.value.code == 0 and "canvas-toolbox" in capsys.readouterr().out
