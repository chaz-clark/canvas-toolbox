"""#1017: from a Canvas user ID (or de-id code) the instructor gives, deid_lookup finds
that student's de-id keys and de-identified copies in one assignment's grading folder.
The tool reads the keymap; its output holds only that student's keys and copy paths,
never a name, a raw filename or another student's key."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import deid_lookup  # noqa: E402
from grader_deidentify_databricks import key_for  # noqa: E402

# Visibly fake names (fake names), chosen so a leak is easy to spot in output.
NAMES = ("Zzfake", "Qqpretend", "Xxnotreal")

MASTER = (
    "deid_code,user_id,sortable_name,withdrawn,org_id\n"
    'S-68BC40,900003,"Zzfake, Ann",0,0009001\n'
    'S-1A2B3C,900004,"Qqpretend, Bo",1,0009002\n'
    'S-ABCDEF,900005,"Xxnotreal, Cy",0,0009003\n'
    'S-123456,900006,"Zzfake, Dee",1,0009004\n'
)

# Raw filenames as grader_fetch saves them, plus one dropped in by hand with a name.
RAW = {
    "own": "kc1_900003.docx",
    "comment": "kc1_900003_c55.pdf",           # a file attached to a comment (#902)
    "other": "kc1_900004.docx",                 # another student
    "set_aside": "kc1_900005.docx",             # copy waiting in _REVIEW/
    "named": "Zzfake_Ann_essay_900003.docx",    # not grader_fetch's shape: never matched
}
KEY = {k: key_for(v, "KC1") for k, v in RAW.items()}


def _course(tmp_path: Path, *, master: str | None = MASTER, keymap: dict | None = None):
    m = tmp_path / ".deid_master.csv"
    if master is not None:
        m.write_text(master, encoding="utf-8")
    cd = tmp_path / "grading" / "kc1"
    deid = cd / "submissions_deid"
    (deid / "_REVIEW").mkdir(parents=True)
    if keymap is None:
        keymap = {KEY[k]: v for k, v in RAW.items()}
    (cd / ".keymap.json").write_text(json.dumps({"_warning": "x", "map": keymap}),
                                     encoding="utf-8")
    for k in ("own", "comment", "other", "named"):
        (deid / f"{KEY[k]}.md").write_text("# Submission\n", encoding="utf-8")
    (deid / "_REVIEW" / f"{KEY['set_aside']}.md").write_text("# held\n", encoding="utf-8")
    return m, cd


def _run(capsys, *argv):
    code = deid_lookup.main([str(a) for a in argv])
    out, err = capsys.readouterr()
    both = out + err
    for name in NAMES:
        assert name not in both, f"name leaked: {name}"
    for raw in RAW.values():
        assert raw not in both, f"raw filename leaked: {raw}"
    assert "Traceback" not in both
    return code, out, err


def _copy(cd: Path, key: str) -> str:
    # --challenge-dir goes through resolve_challenge_dir (#44), so paths are absolute.
    return str(cd.resolve() / "submissions_deid" / f"{key}.md")


def test_user_id_gives_that_students_keys_and_copies(tmp_path, capsys):
    m, cd = _course(tmp_path)
    code, out, err = _run(capsys, "--user-id", "900003", "--challenge-dir", cd,
                          "--master", m)
    assert code == 0
    # The submission's own file first, then the comment's file.
    assert out == ("key,deid_copy\n"
                   f"{KEY['own']},{_copy(cd, KEY['own'])}\n"
                   f"{KEY['comment']},{_copy(cd, KEY['comment'])}\n")
    assert "2 de-identified copies for user ID 900003" in err


def test_no_other_students_key_is_printed(tmp_path, capsys):
    m, cd = _course(tmp_path)
    _, out, err = _run(capsys, "--user-id", "900003", "--challenge-dir", cd, "--master", m)
    for k in ("other", "set_aside", "named"):
        assert KEY[k] not in out + err
    assert "900004" not in out + err and "900005" not in out + err


def test_code_gives_the_same_keys(tmp_path, capsys):
    m, cd = _course(tmp_path)
    code, out, _ = _run(capsys, "--code", "s-68bc40", "--challenge-dir", cd, "--master", m)
    assert code == 0
    assert out.splitlines()[1:] == [f"{KEY['own']},{_copy(cd, KEY['own'])}",
                                    f"{KEY['comment']},{_copy(cd, KEY['comment'])}"]


def test_set_aside_copy_is_named_but_no_path_given(tmp_path, capsys):
    m, cd = _course(tmp_path)
    code, out, err = _run(capsys, "--user-id", "900005", "--challenge-dir", cd,
                          "--master", m)
    assert code == 0
    assert out == f"key,deid_copy\n{KEY['set_aside']},set aside\n"
    assert "_REVIEW" not in out
    assert "instructor checks it" in err


def test_unknown_user_id_is_a_plain_message(tmp_path, capsys):
    m, cd = _course(tmp_path)
    code, out, err = _run(capsys, "--user-id", "912345", "--challenge-dir", cd,
                          "--master", m)
    assert code == 1 and out == ""
    assert "No student has the user ID 912345" in err
    for k in KEY.values():
        assert k not in err


def test_unknown_code_is_a_plain_message(tmp_path, capsys):
    m, cd = _course(tmp_path)
    code, out, err = _run(capsys, "--code", "S-0000AA", "--challenge-dir", cd, "--master", m)
    assert code == 1 and out == ""
    assert "No student has the code S-0000AA" in err


def test_inactive_student_with_a_copy_is_flagged(tmp_path, capsys):
    m, cd = _course(tmp_path)
    code, out, err = _run(capsys, "--user-id", "900004", "--challenge-dir", cd,
                          "--master", m)
    assert code == 0
    assert out == f"key,deid_copy\n{KEY['other']},{_copy(cd, KEY['other'])}\n"
    assert "enrollment is inactive" in err


def test_inactive_student_without_a_copy_is_a_plain_message(tmp_path, capsys):
    m, cd = _course(tmp_path)
    code, out, err = _run(capsys, "--user-id", "900006", "--challenge-dir", cd,
                          "--master", m)
    assert code == 1 and out == ""
    assert "No de-identified copy for user ID 900006" in err
    assert "enrollment is inactive" in err


def test_without_the_master_the_keys_still_come_back(tmp_path, capsys):
    m, cd = _course(tmp_path, master=None)
    code, out, err = _run(capsys, "--user-id", "900003", "--challenge-dir", cd,
                          "--master", m)
    assert code == 0 and len(out.splitlines()) == 3
    assert "wasn't checked" in err


def test_code_needs_the_master(tmp_path, capsys):
    m, cd = _course(tmp_path, master=None)
    code, out, err = _run(capsys, "--code", "S-68BC40", "--challenge-dir", cd, "--master", m)
    assert code == 2 and out == "" and "isn't there yet" in err


def test_missing_keymap_is_a_plain_message(tmp_path, capsys):
    m, cd = _course(tmp_path)
    (cd / ".keymap.json").unlink()
    code, out, err = _run(capsys, "--user-id", "900003", "--challenge-dir", cd,
                          "--master", m)
    assert code == 2 and out == ""
    assert "no de-identified copies yet" in err


@pytest.mark.parametrize("text", [
    "not json Zzfake",
    json.dumps(["Zzfake_Ann_essay_900003.docx"]),
    json.dumps({"map": ["Zzfake"]}),
])
def test_unreadable_keymap_is_refused_without_its_content(tmp_path, capsys, text):
    m, cd = _course(tmp_path)
    (cd / ".keymap.json").write_text(text, encoding="utf-8")
    code, out, err = _run(capsys, "--user-id", "900003", "--challenge-dir", cd,
                          "--master", m)
    assert code == 2 and out == ""
    assert "keymap" in err


def test_a_key_not_shaped_like_one_is_never_printed(tmp_path, capsys):
    m, cd = _course(tmp_path, keymap={"Zzfake Ann": "kc1_900003.docx",
                                      KEY["comment"]: RAW["comment"]})
    code, out, err = _run(capsys, "--user-id", "900003", "--challenge-dir", cd,
                          "--master", m)
    assert code == 0
    assert out == f"key,deid_copy\n{KEY['comment']},{_copy(cd, KEY['comment'])}\n"
    assert "1 entry" in err


def test_a_folder_that_isnt_there_is_a_plain_message(tmp_path, capsys):
    m, _ = _course(tmp_path)
    code, out, err = _run(capsys, "--user-id", "900003", "--challenge-dir",
                          tmp_path / "grading" / "nope", "--master", m)
    assert code == 2 and out == "" and "isn't there" in err


def test_user_id_must_be_digits_and_is_not_echoed(tmp_path, capsys):
    m, cd = _course(tmp_path)
    code, out, err = _run(capsys, "--user-id", "Zzfake Ann", "--challenge-dir", cd,
                          "--master", m)
    assert code == 2 and out == ""
    assert "isn't a Canvas user ID" in err


def test_user_id_alone_gives_code_and_status(tmp_path, capsys):
    m, _ = _course(tmp_path)
    code, out, _ = _run(capsys, "--user-id", "900004", "--master", m)
    assert code == 0 and out == "deid_code,user_id,withdrawn\nS-1A2B3C,900004,1\n"
    code, out, err = _run(capsys, "--user-id", "912345", "--master", m)
    assert code == 1 and out == "" and "No student has the user ID 912345" in err


def test_challenge_dir_does_not_go_with_all_ids(tmp_path, capsys):
    m, cd = _course(tmp_path)
    with pytest.raises(SystemExit) as e:
        deid_lookup.main(["--all-ids", "--challenge-dir", str(cd), "--master", str(m)])
    assert e.value.code == 2


@pytest.mark.parametrize("cmd", [
    "uv run python lib/tools/deid_lookup.py --user-id 900003 --challenge-dir grading/kc1",
    "uv run python canvas-toolbox/lib/tools/deid_lookup.py --code S-68BC40 "
    "--challenge-dir grading/kc1",
])
def test_grade_guardian_lets_the_lookup_run(cmd):
    from grade_guardian import evaluate
    assert evaluate("Bash", {"command": cmd}) is None


@pytest.mark.parametrize("uid", ["９００００３", "9" * 5000])
def test_user_id_must_be_ascii_digits_of_sane_length(tmp_path, capsys, uid):
    """Full-width digits pass \\d, and int() of a 5000-digit string raises."""
    m, cd = _course(tmp_path)
    code, out, err = _run(capsys, "--user-id", uid, "--challenge-dir", cd, "--master", m)
    assert code == 2 and out == "" and "isn't a Canvas user ID" in err


@pytest.mark.parametrize("bad_key", [
    "ZzfakeAnn-ABC123",                  # name-shaped, hex suffix, not key_for's hash
    KEY["own"] + "\n",                   # a real key with a trailing newline
    "KC1-" + "0" * 6,                    # the right prefix, the wrong hash
])
def test_only_keys_the_adapters_made_are_printed(tmp_path, capsys, bad_key):
    m, cd = _course(tmp_path, keymap={bad_key: RAW["own"],
                                      KEY["comment"]: RAW["comment"]})
    (cd / "submissions_deid" / "ZzfakeAnn-ABC123.md").write_text("x", encoding="utf-8")
    code, out, err = _run(capsys, "--user-id", "900003", "--challenge-dir", cd,
                          "--master", m)
    assert code == 0
    assert out == f"key,deid_copy\n{KEY['comment']},{_copy(cd, KEY['comment'])}\n"
    assert "ZzfakeAnn" not in out + err and "1 entry" in err


def test_a_challenge_dir_inside_the_toolkit_is_refused(tmp_path, capsys):
    m, _ = _course(tmp_path)
    inside = Path(deid_lookup.__file__).resolve().parents[2] / "grading" / "kc1"
    with pytest.raises(SystemExit) as e:
        deid_lookup.main(["--user-id", "900003", "--challenge-dir", str(inside),
                          "--master", str(m)])
    assert e.value.code == 7


def test_grade_guardian_read_denial_points_to_the_lookup():
    from grade_guardian import evaluate
    msg = evaluate("Read", {"file_path": "grading/kc1/.keymap.json"})
    assert msg and "deid_lookup.py --user-id" in msg and "--challenge-dir" in msg
