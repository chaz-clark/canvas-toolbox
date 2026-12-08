"""Tests — course_audit can skip chosen checks, and always says which (#536).

A check that doesn't apply to a course (no syllabus page by design, say) made every
run roll up to REVIEW or NEEDS_ATTENTION. `--skip` leaves named checks out; the
verdict is worked out from the checks that ran, and the text, the JSON and the
saved audit record all list what was skipped, so a HEALTHY with checks skipped is
never mistaken for a full one. Accessibility can't be skipped: it's a legal duty.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import course_audit as ca  # noqa: E402

CLEAN = {"rubric_coverage": {"missing_rubrics": 0, "decorative_rubrics": 0},
         "rubric_quality": {"verdict": "meets_criteria"}}


@pytest.fixture
def audit(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    ran = []

    def fake_specialist(tool_file, course_id, allow_enrolled, json_flag="--json"):
        ran.append(tool_file)
        return {"course_name": "Fake Course"}
    monkeypatch.setattr(ca, "run_specialist", fake_specialist)
    # Every check that runs is clean except the syllabus, which is a hard finding.
    monkeypatch.setattr(ca, "_headline", lambda key, d: (2, "missing", ["syllabus: add it"])
                        if key == "syllabus" else (0, "ok", []))

    def go(*argv):
        monkeypatch.setattr(sys, "argv", ["course_audit.py", "--course-id", "1", *argv])
        with pytest.raises(SystemExit) as exc:
            ca.main()
        return exc.value.code
    return {"go": go, "ran": ran, "tmp": tmp_path}


def test_without_skip_the_failing_check_drags_the_verdict(audit, capsys):
    assert audit["go"]() == 1
    assert "NEEDS_ATTENTION" in capsys.readouterr().out


def test_a_skipped_check_doesnt_run_and_the_verdict_comes_from_the_rest(audit, capsys):
    assert audit["go"]("--skip", "syllabus") == 0
    out = capsys.readouterr().out
    assert "syllabus_audit.py" not in audit["ran"]
    assert "HEALTHY" in out and "Skipped (1): Syllabus" in out
    assert "not a full audit" in out


def test_the_json_and_the_saved_record_list_what_was_skipped(audit, capsys):
    audit["go"]("--skip", "syllabus,clo_quality", "--json")
    payload = json.loads(capsys.readouterr().out)
    assert payload["skipped"] == ["syllabus", "clo_quality"] and payload["overall"] == "HEALTHY"
    assert "syllabus" not in payload["specialists"]
    record = json.loads((audit["tmp"] / ".canvas" / "audit" / "1.json").read_text())
    assert record["skipped"] == ["syllabus", "clo_quality"]


def test_accessibility_cant_be_skipped(audit, capsys):
    assert audit["go"]("--full", "--skip", "accessibility") == 2
    assert audit["ran"] == []
    assert "can't be skipped" in capsys.readouterr().err


def test_an_unknown_check_name_is_refused_with_the_names(audit, capsys):
    assert audit["go"]("--skip", "syllabuss") == 2
    err = capsys.readouterr().err
    assert audit["ran"] == [] and "syllabuss" in err and "rubric_coverage" in err


def test_a_full_only_check_needs_full(audit, capsys):
    assert audit["go"]("--skip", "workload") == 2
    assert "--full" in capsys.readouterr().err


def test_skipping_every_check_is_refused(audit, capsys):
    assert audit["go"]("--skip", "rubric_coverage,rubric_quality,syllabus,clo_quality") == 2
    assert audit["ran"] == []
