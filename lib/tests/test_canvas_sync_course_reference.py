"""Named course references refresh locally and never replace the primary course."""
import json
import os
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import canvas_sync  # noqa: E402


def test_named_reference_refresh_uses_an_isolated_child_and_restores_primary(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "339374")
    monkeypatch.setenv("INPERSON_MASTER_REFERENCE", "406102")
    monkeypatch.setattr(canvas_sync, "CANVAS_COURSE_ID", "339374")
    guarded = []
    refreshed = []
    monkeypatch.setattr(canvas_sync, "_headers", lambda: {"Authorization": "stub"})
    monkeypatch.setattr(canvas_sync, "_course_guard",
                        lambda *a, **kw: guarded.append((a, kw)))
    monkeypatch.setattr(canvas_sync, "cmd_init",
                        lambda **kw: refreshed.append((Path.cwd(), canvas_sync.CANVAS_COURSE_ID)))

    canvas_sync.cmd_pull_reference("INPERSON_MASTER_REFERENCE", "inperson-master")

    assert guarded[0][0][2:4] == ("406102", "read")
    assert refreshed == [(tmp_path / "inperson-master", "406102")]
    assert canvas_sync.CANVAS_COURSE_ID == "339374"
    assert os.environ["CANVAS_COURSE_ID"] == "339374"
    assert Path.cwd() == tmp_path
    assert (tmp_path / "inperson-master").is_dir()
    marker = json.loads((tmp_path / "inperson-master" / ".canvas" / "reference.json").read_text())
    assert marker == {"reference": "INPERSON_MASTER_REFERENCE", "course_id": "406102"}
    readme = (tmp_path / "inperson-master" / "REFERENCE.md").read_text()
    assert "read-only" in readme.lower() and "Canvas course 406102" in readme


@pytest.mark.parametrize(("reference", "destination", "reference_id"), [
    ("INPERSON_MASTER_REFERENCE", "nested/inperson", "406102"),
    ("MASTER_COURSE_ID", "inperson-master", "406102"),
    ("INPERSON_MASTER_REFERENCE", "grading", "406102"),
    ("INPERSON_MASTER_REFERENCE", "inperson-master", "not-a-course-id"),
])
def test_invalid_reference_or_destination_stops_before_guard_or_local_write(
        tmp_path, monkeypatch, reference, destination, reference_id):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "339374")
    monkeypatch.setenv("INPERSON_MASTER_REFERENCE", reference_id)
    monkeypatch.setattr(canvas_sync, "CANVAS_COURSE_ID", "339374")
    monkeypatch.setattr(canvas_sync, "_course_guard",
                        lambda *a, **kw: pytest.fail("guard should not run for invalid input"))

    with pytest.raises(SystemExit):
        canvas_sync.cmd_pull_reference(reference, destination)

    assert not (tmp_path / "inperson-master").exists()
    assert canvas_sync.CANVAS_COURSE_ID == "339374"
    assert os.environ["CANVAS_COURSE_ID"] == "339374"
    assert Path.cwd() == tmp_path


def test_destination_from_another_course_cannot_be_reused(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "339374")
    monkeypatch.setenv("INPERSON_MASTER_REFERENCE", "406102")
    monkeypatch.setattr(canvas_sync, "CANVAS_COURSE_ID", "339374")
    dest = tmp_path / "inperson-master" / ".canvas"
    dest.mkdir(parents=True)
    (dest / "index.json").write_text('{"course_id": "339374"}', encoding="utf-8")
    monkeypatch.setattr(canvas_sync, "_course_guard",
                        lambda *a, **kw: pytest.fail("wrong-course destination must stop first"))

    with pytest.raises(SystemExit, match="already tracks Canvas course 339374"):
        canvas_sync.cmd_pull_reference("INPERSON_MASTER_REFERENCE", "inperson-master")

    assert canvas_sync.CANVAS_COURSE_ID == "339374"
    assert os.environ["CANVAS_COURSE_ID"] == "339374"
    assert Path.cwd() == tmp_path


def test_destination_description_prevents_reusing_a_reference_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "339374")
    monkeypatch.setenv("INPERSON_MASTER_REFERENCE", "406102")
    monkeypatch.setattr(canvas_sync, "CANVAS_COURSE_ID", "339374")
    dest = tmp_path / "inperson-master"
    dest.mkdir()
    (dest / "REFERENCE.md").write_text(
        "This mirror is for `OTHER_REFERENCE` (Canvas course 999999).", encoding="utf-8")
    monkeypatch.setattr(canvas_sync, "_course_guard",
                        lambda *a, **kw: pytest.fail("wrong-reference destination must stop first"))

    with pytest.raises(SystemExit, match="marked for a different course reference"):
        canvas_sync.cmd_pull_reference("INPERSON_MASTER_REFERENCE", "inperson-master")


def test_failed_reference_refresh_restores_primary_course_context(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "339374")
    monkeypatch.setenv("INPERSON_MASTER_REFERENCE", "406102")
    monkeypatch.setattr(canvas_sync, "CANVAS_COURSE_ID", "339374")
    monkeypatch.setattr(canvas_sync, "_headers", lambda: {})
    monkeypatch.setattr(canvas_sync, "_course_guard", lambda *a, **kw: None)

    def fail_refresh():
        assert canvas_sync.CANVAS_COURSE_ID == "406102"
        raise SystemExit(2)

    monkeypatch.setattr(canvas_sync, "cmd_init", fail_refresh)
    with pytest.raises(SystemExit):
        canvas_sync.cmd_pull_reference("INPERSON_MASTER_REFERENCE", "inperson-master")

    assert canvas_sync.CANVAS_COURSE_ID == "339374"
    assert os.environ["CANVAS_COURSE_ID"] == "339374"
    assert Path.cwd() == tmp_path
