from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import pytest
import yaml

import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import canvas_change_plan as plan  # noqa: E402
import automatic_codex as ac  # noqa: E402
import automatic_mode as am  # noqa: E402


@pytest.fixture
def plan_file(tmp_path, monkeypatch):
    root = tmp_path / "course"
    root.mkdir()
    monkeypatch.setattr(plan, "_COURSE_ENV", root / ".env")
    monkeypatch.setenv("CANVAS_COURSE_ID", "1234")
    monkeypatch.setattr(plan, "_look", lambda ops, root: {  # Canvas as it was reviewed (#1054)
        op["id"]: {"item": op["id"], "state": "s", "there": False, "problem": None} for op in ops})
    folder = root / "week-1"
    folder.mkdir()
    overview = folder / "overview.html"
    overview.write_text("<h1>Week 1</h1>\n", encoding="utf-8")
    assignment = folder / "assignment.json"
    assignment.write_text('{"name":"Week 1 assignment","due_at":"2027-01-05"}\n',
                          encoding="utf-8")
    data = {
        "version": 1,
        "title": "Course redesign",
        "course_id": "1234",
        "door": "two-way",
        "blast_radius": "Course content in the Master course.",
        "operations": [
            {"id": "quiz", "summary": "Update quiz assignments", "tool": "quiz_assign_to.py",
             "depends_on": [],
             "args": ["--title", "Week 1 Quiz", "--clear", "--apply"],
             "source_sha256": "",
             "before": "The quiz is assigned to Everyone.",
             "expected": "Only the intended audience can access it.",
             "validate": "Confirm the account supports differentiated assignments.",
             "verify": "Read the quiz assignments back."},
            {"id": "content", "summary": "Update course files", "tool": "canvas_sync.py",
             "depends_on": ["quiz"],
             "args": ["--update", "week-1/overview.html"],
             "source_sha256": hashlib.sha256(overview.read_bytes()).hexdigest(),
             "before": "The local items differ from Canvas.",
             "expected": "The local changes appear in Canvas.",
             "validate": "Confirm the selected files are safe to update.",
             "verify": "Read each changed item back from Canvas."},
            {"id": "dates", "summary": "Update assignment dates", "tool": "canvas_sync.py",
             "depends_on": ["content"],
             "args": ["--update", "week-1/assignment.json"],
             "source_sha256": hashlib.sha256(assignment.read_bytes()).hexdigest(),
             "before": "Assignments have the earlier date.",
             "expected": "The intended date is set.",
             "validate": "Confirm every matching assignment target.",
             "verify": "Read the assignment dates back from Canvas."},
        ],
    }
    path = root / "change-plan.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_preview_displays_plan_and_hash_without_running_writes(plan_file, capsys, monkeypatch):
    monkeypatch.setattr(plan.subprocess, "run", lambda *a, **k: pytest.fail("preview ran a writer"))
    assert plan.run(plan_file, apply=False) == 0
    out = capsys.readouterr().out
    digest = hashlib.sha256(plan_file.read_bytes()).hexdigest()
    assert digest in out
    assert "Week 1 Quiz" in out and "week-1/overview.html" in out
    assert "Clear all assignment targets from the published Classic Quiz 'Week 1 Quiz'" in out
    assert "exact file 'week-1/overview.html'" in out
    assert "week-1/assignment.json" in out
    assert "Depends on: content" in out
    assert "Preview only" in out


def test_apply_checks_reviewed_hash_and_stops_at_first_failed_operation(
        plan_file, monkeypatch, capsys):
    digest = hashlib.sha256(plan_file.read_bytes()).hexdigest()
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        if len(calls) != 2:  # the writer says so itself (#1053)
            Path(kwargs["env"]["CB_CHANGE_RESULT"]).write_text('{"result": "done", "reason": null}')
        return type("Result", (), {"returncode": 2 if len(calls) == 2 else 0})()

    monkeypatch.setattr(plan.subprocess, "run", fake_run)
    plan.run(plan_file, apply=False)
    assert plan.run(plan_file, apply=True, expected_hash=digest) == 2
    assert len(calls) == 2
    assert calls[0][0][-1] == "--apply"
    assert calls[1][0][-2:] == ["--update", "week-1/overview.html"]
    captured = capsys.readouterr()
    assert "later operations did not run" in captured.err
    logs = list(plan_file.parent.glob("change-plan.run-*.json"))
    assert len(logs) == 1
    log = json.loads(logs[0].read_text(encoding="utf-8"))
    assert log["approval"]["reviewed_sha256"] == digest
    assert [item["status"] for item in log["operations"]] == [
        "completed", "failed", "not_tried"]


def test_apply_refuses_a_plan_changed_after_review(plan_file, monkeypatch):
    monkeypatch.setattr(plan.subprocess, "run", lambda *a, **k: pytest.fail("writer ran"))
    with pytest.raises(ValueError, match="changed after review"):
        plan.run(plan_file, apply=True, expected_hash="0" * 64)


def test_plan_rejects_a_course_file_changed_after_review(plan_file):
    (plan_file.parent / "week-1" / "overview.html").write_text(
        "<h1>Changed after review</h1>\n", encoding="utf-8")
    with pytest.raises(ValueError, match="course file changed after review"):
        plan._read_plan(plan_file)


def test_section_quiz_action_says_existing_overrides_are_preserved():
    action = plan._render_action("quiz_assign_to.py", [
        "--title", "Week 1 Quiz", "--section-id", "456", "--apply"])
    assert "Section IDs 456" in action
    assert "preserving all existing assignment overrides" in action


def test_plan_rejects_a_writer_outside_course_design(plan_file):
    data = yaml.safe_load(plan_file.read_text(encoding="utf-8"))
    data["operations"][0]["tool"] = "student_late_accommodation.py"
    plan_file.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="supported course-design writer"):
        plan._read_plan(plan_file)


def test_plan_rejects_student_specific_quiz_targets(plan_file):
    data = yaml.safe_load(plan_file.read_text(encoding="utf-8"))
    operation = data["operations"][0]
    operation["args"] = ["--title", "Week 1 Quiz", "--student-id", "987", "--apply"]
    plan_file.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="cannot target individual students"):
        plan._read_plan(plan_file)


def test_plan_is_bound_to_the_course_folder(plan_file, monkeypatch):
    monkeypatch.setenv("CANVAS_COURSE_ID", "5678")
    with pytest.raises(ValueError, match="must match this course folder"):
        plan._read_plan(plan_file)


def test_plan_rejects_a_dependency_that_is_not_an_earlier_operation(plan_file):
    data = yaml.safe_load(plan_file.read_text(encoding="utf-8"))
    data["operations"][0]["depends_on"] = ["content"]
    plan_file.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="earlier operation"):
        plan._read_plan(plan_file)


def test_automatic_mode_grants_only_the_exact_operations_in_the_reviewed_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_THREAD_ID", "thread-1")
    root = tmp_path / "course"
    (root / ".git").mkdir(parents=True)
    (root / ".codex").mkdir()
    assert am.turn_on(root)
    hooks = root / ".codex" / "hooks.json"
    hooks.write_text('{"hooks": {"x": "automatic_codex.py"}}', encoding="utf-8")
    ac.handle({"hook_event_name": "SessionStart", "session_id": "s1"}, root)
    ac.handle({"hook_event_name": "UserPromptSubmit", "turn_id": "t1"}, root)

    argv = ["lib/tools/canvas_change_plan.py", "change-plan.yaml", "--apply",
            "--sha256", "abc123"]
    command = "uv run python " + " ".join(argv)
    assert not ac.handle({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                          "tool_input": {"command": command}, "turn_id": "t1"}, root)
    env = {"CODEX_THREAD_ID": "thread-1"}
    am.refuse_without_codex_pass(root, argv, env)
    nonce = env["CANVAS_APPROVED_BATCH_NONCE"]
    operations = [{"tool": "canvas_sync.py", "path": "/tool/canvas_sync.py",
                   "args": ["--update", "week-1"], "course_switch": None}]
    ac.begin_approved_batch(root, nonce, "abc123", operations, argv=argv)

    assert ac.consume_approved_batch(root, nonce, "canvas_sync.py", "/tool/canvas_sync.py",
                                     ["--update", "week-1"], None)
    assert not ac.consume_approved_batch(root, nonce, "canvas_sync.py", "/tool/canvas_sync.py",
                                         ["--update", "week-2"], None)
    ac.end_approved_batch(root, nonce)
    assert not ac.consume_approved_batch(root, nonce, "canvas_sync.py", "/tool/canvas_sync.py",
                                         ["--update", "week-1"], None)


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="Windows can't change the time zone in a test")
def test_a_changed_items_dates_are_shown_in_local_time_not_the_files_utc(tmp_path, monkeypatch):
    monkeypatch.setenv("TZ", "America/Denver")
    time.tzset()
    try:
        (tmp_path / "lab.json").write_text(
            '{"name": "Lab", "due_at": "2026-09-27T05:59:00Z", "lock_at": null}', encoding="utf-8")
        shown = plan._contents({"tool": "canvas_sync.py", "args": ["--update", "lab.json"]}, tmp_path)
        page = plan._contents({"tool": "canvas_sync.py", "args": ["--update", "page.html"]}, tmp_path)
    finally:
        monkeypatch.undo()
        time.tzset()
    assert shown == ["Due: Sep 26, 2026, 11:59 PM MDT"] and page == []
