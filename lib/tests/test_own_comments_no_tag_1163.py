"""Tests: words the instructor wrote reach the student without a disclosure tag, AI-drafted
ones always keep theirs, and the approval says which (#1163). In Codex, an instructor's own
comment had gone out ending with "script graded, instructor reviewed"."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
import _disclosure_tags as dt  # noqa: E402
import grader_push as gp  # noqa: E402
import grader_push_comments as gpc  # noqa: E402
from test_plain_prompts_610 import GC, GP, _ask, course  # noqa: E402,F401

PC = "uv run python lib/tools/grader_push_comments.py --task-dir grading/lab3 --assignment-id 77 --update"
OWN = "goes without a disclosure tag, as words you wrote yourself. Deny if the AI drafted any of it."


@pytest.fixture
def send(monkeypatch, tmp_path, capsys):
    """grader_push for one student; returns (exit code, what Canvas was sent, output)."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CANVAS_DISCLOSURE_DEFAULT", raising=False)
    for k, v in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://canvas.invalid"), ("CANVAS_COURSE_ID", "42")):
        monkeypatch.setenv(k, v)
    (tmp_path / "ch").mkdir()
    (tmp_path / "r.csv").write_text("user_id,comment\n900001,See me about the lab (fake)\n")
    sent: list = []
    monkeypatch.setattr(gp, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(gp, "fetch_submissions", lambda *a, **k: [{"user_id": 900001, "posted_at": "2026-12-01T00:00:00Z"}])
    monkeypatch.setattr(gp, "send_once", lambda *a, **k: sent.append(str((a, k))) or ("confirmed", 1, True))

    def go(*flags, roster=True):
        monkeypatch.setattr(sys, "argv", ["grader_push.py", "--challenge-dir", str(tmp_path / "ch"), "--assignment-id", "7",
                                          *(["--roster-csv", str(tmp_path / "r.csv")] if roster else []), "--yes", *flags])
        code = gp.main()
        out = capsys.readouterr()
        return code, sent, out.out + out.err
    return go


def test_the_instructors_words_are_sent_as_they_are(send):
    code, sent, out = send("--disclosure", "instructor", "--update")
    assert code == 0 and len(sent) == 1 and "See me about the lab (fake)" in sent[0]
    assert "graded" not in sent[0] and "drafted" not in sent[0]
    assert "No disclosure tag is added" in out


def test_without_saying_so_a_comment_keeps_its_tag(send):
    _code, sent, out = send("--update")
    assert "AI drafted, instructor reviewed" in sent[0] and "--disclosure instructor" in out


def test_the_ai_graders_feedback_files_refuse_it(send):
    code, sent, out = send("--disclosure", "instructor", "--update", roster=False)
    assert code == 1 and sent == [] and "keep their disclosure tag" in out


def test_staged_ai_comments_refuse_it(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["grader_push_comments.py", "--task-dir", "x", "--assignment-id", "7",
                                      "--disclosure", "instructor"])
    with pytest.raises(SystemExit) as e:
        gpc.main()
    assert e.value.code == 2


def test_it_can_never_be_a_courses_setting(monkeypatch, send):
    monkeypatch.setenv("CANVAS_DISCLOSURE_DEFAULT", "instructor")
    assert gp.resolve_disclosure_kind(None) == "ai"
    _code, sent, _out = send("--update")
    assert "AI drafted, instructor reviewed" in sent[0]


def test_every_real_tag_is_still_added():
    for kind, tag in dt.DISCLOSURE_TAGS.items():
        assert gp.append_disclosure_tag("Nice (fake)", kind).endswith(tag)
    assert gp.append_disclosure_tag("Nice (fake)", "instructor") == "Nice (fake)"
    assert "instructor" not in dt.DISCLOSURE_TAGS  # an empty tag would match every comment


@pytest.mark.parametrize("cmd", [f"{GP} --update --roster-csv r.csv", f"{GC} --update", f"{GC} --update --whole-group",
                                 f"{GC} --update --grade-individually", PC, f"{GP} --update"])
def test_the_approval_says_which_tag(course, cmd):  # noqa: F811
    assert 'ends with: "— AI drafted, instructor reviewed"' in _ask(cmd)
    assert 'ends with: "— script graded, AI-drafted comment, instructor approved"' in _ask(f"{cmd} --disclosure hybrid")
    (course / ".env").write_text("CANVAS_COURSE_ID=4242\nCANVAS_DISCLOSURE_DEFAULT=ai-ta\n")
    assert 'ends with: "— AI drafted, TA reviewed"' in _ask(cmd)


def test_the_approval_says_when_there_is_none(course):  # noqa: F811
    for cmd in (f"{GP} --update --roster-csv r.csv", f"{GC} --update"):
        assert OWN in _ask(f"{cmd} --disclosure instructor") and OWN in _ask(f"{cmd} --disclosure=instructor")
    (course / ".env").write_text("CANVAS_COURSE_ID=4242\nCANVAS_DISCLOSURE_DEFAULT=instructor\n")
    assert OWN not in _ask(f"{GC} --update")  # the setting doesn't count, here or in the tool


@pytest.mark.parametrize("line", ["CANVAS_DISCLOSURE_DEFAULT = hybrid", "export CANVAS_DISCLOSURE_DEFAULT=hybrid",
                                  'CANVAS_DISCLOSURE_DEFAULT=" hybrid "'])
def test_the_approval_reads_the_setting_as_the_tool_does(course, line):  # noqa: F811
    (course / ".env").write_text(f"CANVAS_COURSE_ID=4242\n{line}\n")
    assert "script graded, AI-drafted comment" in _ask(f"{GP} --update")


def test_the_approval_never_names_the_wrong_tag(course):  # noqa: F811
    assert "script graded, AI-drafted" in _ask(f"CANVAS_DISCLOSURE_DEFAULT=hybrid {GP} --update")
    assert "script graded, AI-drafted" in _ask(f"{PC} --disclos hybrid")
    assert "Each comment from the feedback files ends with" in _ask(f"{GP} --update --default-comment 'See me'")
    both = _ask(f'{GP.replace("grading/lab3", chr(34) + "grading/lab3" + chr(34))} --update && {GC} --update --disclosure instructor')
    assert "Any comment goes without" not in both and "Deny if the AI drafted any" in both


@pytest.mark.parametrize("row", ["comment_file\n900001,feedback/KC1-FAKE.md",
                                 'comment\n900001,"Nice (fake) — AI drafted, instructor reviewed"'])
def test_a_comment_the_ai_drafted_is_refused(send, tmp_path, row):
    (tmp_path / "ch" / "feedback").mkdir()
    (tmp_path / "ch" / "feedback" / "KC1-FAKE.md").write_text("## Comment to student\n\nNice (fake)\n")
    (tmp_path / "r.csv").write_text(f"user_id,{row}\n")
    code, sent, out = send("--disclosure", "instructor", "--update")
    assert code == 1 and sent == [] and "keeps its tag" in out


def test_automatic_mode_never_sends_them_without_a_click(tmp_path, monkeypatch):
    import test_automatic_codex_784 as codex
    root = tmp_path / "course"
    (root / ".git").mkdir(parents=True)
    (root / ".codex").mkdir()
    (root / ".codex" / "config.toml").write_text('approvals_reviewer = "user"\n')
    codex._on(root)
    run = f"{GC} --update --yes"
    out = codex._bash(root, f"{run} --disclosure instructor")
    assert codex._denied(out) and "own words" in out["hookSpecificOutput"]["permissionDecisionReason"]
    assert codex._bash(root, run) is None  # the same change with a tag still goes through


def test_claude_codes_automatic_mode_asks_too(monkeypatch):
    import automatic_mode
    import grade_guardian as gg
    monkeypatch.setattr(automatic_mode, "is_on", lambda root: True)
    monkeypatch.setattr(gg, "_human_turn", lambda path: ([], True))
    assert gg.automatic_allow("Bash", {"command": f"{GC} --update"}, "t", None)
    assert gg.automatic_allow("Bash", {"command": f"{GC} --update --disclosure instructor"}, "t", None) is None


def test_grades_alone_say_nothing_about_a_tag(course):  # noqa: F811
    assert "ends with" not in _ask(f"{GP} --update --grade-only")
