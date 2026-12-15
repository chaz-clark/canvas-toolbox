"""#853: deid_lookup prints a code's user id and withdrawn status, or every student's,
and never a name, whatever the de-id master holds."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import deid_lookup  # noqa: E402

# Visibly fake names (fake names), chosen so a leak is easy to spot in output.
NAMES = ("Zzfake", "Qqpretend", "Xxnotreal")

STANDARD = (
    "deid_code,user_id,sortable_name,withdrawn,org_id\n"
    'S-68BC40,900003,"Zzfake, Ann",0,0009001\n'
    'S-1A2B3C,900004,"Qqpretend, Bo",1,0009002\n'
    'S-ABCDEF,900005,"Xxnotreal, Cy",0,0009003\n'
)


def _master(tmp_path: Path, text: str) -> Path:
    p = tmp_path / ".deid_master.csv"
    p.write_text(text, encoding="utf-8")
    return p


def _run(capsys, *argv):
    code = deid_lookup.main(list(argv))
    out, err = capsys.readouterr()
    for name in NAMES:
        assert name not in out and name not in err, f"name leaked: {name}"
    return code, out, err


def test_code_prints_code_user_id_withdrawn_only(tmp_path, capsys):
    m = _master(tmp_path, STANDARD)
    code, out, _ = _run(capsys, "--code", "s-1a2b3c", "--master", str(m))
    assert code == 0
    assert out == "deid_code,user_id,withdrawn\nS-1A2B3C,900004,1\n"


def test_unknown_code_exits_1(tmp_path, capsys):
    m = _master(tmp_path, STANDARD)
    code, out, err = _run(capsys, "--code", "S-0000AA", "--master", str(m))
    assert code == 1 and out == ""
    assert "No student has the code S-0000AA" in err


def test_all_ids_prints_ids_and_status(tmp_path, capsys):
    m = _master(tmp_path, STANDARD)
    code, out, err = _run(capsys, "--all-ids", "--master", str(m))
    assert code == 0
    assert out == "user_id,withdrawn\n900003,0\n900004,1\n900005,0\n"
    assert "3 student(s): 2 active, 1 inactive." in err


def test_name_column_first_still_never_printed(tmp_path, capsys):
    text = ("sortable_name,deid_code,withdrawn,user_id\n"
            '"Zzfake, Ann",S-68BC40,0,900003\n')
    m = _master(tmp_path, text)
    code, out, _ = _run(capsys, "--code", "S-68BC40", "--master", str(m))
    assert code == 0 and out.endswith("S-68BC40,900003,0\n")
    code, out, _ = _run(capsys, "--all-ids", "--master", str(m))
    assert out == "user_id,withdrawn\n900003,0\n"


def test_unquoted_name_shifting_columns_is_never_shown(tmp_path, capsys):
    # A name with a stray comma, not quoted: every column after it moves over.
    text = ("deid_code,user_id,sortable_name,withdrawn,org_id\n"
            "S-68BC40,900003,Zzfake, Ann,0,0009001\n"
            'S-1A2B3C,900004,"Qqpretend, Bo",1,0009002\n')
    m = _master(tmp_path, text)
    code, out, err = _run(capsys, "--all-ids", "--master", str(m))
    assert code == 0
    assert out == "user_id,withdrawn\n900004,1\n"
    assert "1 row(s) of the de-id master don't fit" in err
    code, out, _ = _run(capsys, "--code", "S-68BC40", "--master", str(m))
    assert code == 1 and out == ""


def test_name_in_user_id_or_withdrawn_column_is_never_printed(tmp_path, capsys):
    text = ("deid_code,user_id,sortable_name,withdrawn\n"
            "S-68BC40,Zzfake,x,0\n"
            "S-1A2B3C,900004,x,Qqpretend\n")
    m = _master(tmp_path, text)
    code, out, err = _run(capsys, "--all-ids", "--master", str(m))
    assert out == "user_id,withdrawn\n900004,unknown\n"
    assert "1 student(s): 0 active, 0 inactive, 1 unknown." in err
    assert "1 row(s)" in err


def test_header_without_needed_columns_is_refused_without_a_row(tmp_path, capsys):
    # No header row at all: the first student's row would be taken as the header.
    text = ('S-68BC40,900003,"Zzfake, Ann",0\n'
            'S-1A2B3C,900004,"Qqpretend, Bo",1\n')
    m = _master(tmp_path, text)
    code, out, err = _run(capsys, "--all-ids", "--master", str(m))
    assert code == 2 and out == ""
    assert "doesn't have the columns deid_code, user_id" in err


def test_missing_master_exits_2(tmp_path, capsys):
    code, out, err = _run(capsys, "--code", "S-68BC40",
                          "--master", str(tmp_path / "nope.csv"))
    assert code == 2 and out == ""
    assert "isn't there yet" in err


def test_older_master_without_withdrawn_says_unknown(tmp_path, capsys):
    text = "deid_code,user_id,sortable_name\nS-68BC40,900003,\"Zzfake, Ann\"\n"
    m = _master(tmp_path, text)
    code, out, _ = _run(capsys, "--code", "S-68BC40", "--master", str(m))
    assert code == 0 and out.endswith("S-68BC40,900003,unknown\n")


def test_byte_order_mark_and_crlf_are_read(tmp_path, capsys):
    m = tmp_path / ".deid_master.csv"
    m.write_bytes(b"\xef\xbb\xbf" + STANDARD.replace("\n", "\r\n").encode())
    code, out, _ = _run(capsys, "--code", "S-ABCDEF", "--master", str(m))
    assert code == 0 and out.endswith("S-ABCDEF,900005,0\n")


def test_unreadable_bytes_are_refused_without_a_row(tmp_path, capsys):
    m = tmp_path / ".deid_master.csv"
    m.write_bytes(b"deid_code,user_id,withdrawn\nS-68BC40,900003,0\n\xff\xfeZzfake\n")
    code, out, err = _run(capsys, "--all-ids", "--master", str(m))
    assert code == 2 and out == ""
    assert "isn't a readable CSV file" in err


def test_a_master_built_by_the_toolkit_reads_back(tmp_path, capsys):
    import build_deid_master as b
    rows = [b.student_to_row({"id": 900003, "sortable_name": "Zzfake, Ann",
                              "enrollments": [{"enrollment_state": "active"}]}, "S-", 6),
            b.student_to_row({"id": 900004, "sortable_name": "Qqpretend, Bo",
                              "enrollments": [{"enrollment_state": "inactive"}]}, "S-", 6)]
    import csv
    out_path = tmp_path / ".deid_master.csv"
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(b.render_csv_rows(rows))
    code, out, _ = _run(capsys, "--all-ids", "--master", str(out_path))
    # The master is sorted by name, so the order is the names' order.
    assert sorted(out.splitlines()[1:]) == ["900003,0", "900004,1"]
    code, out, _ = _run(capsys, "--code", rows[1].deid_code, "--master", str(out_path))
    assert out.endswith(f"{rows[1].deid_code},900004,1\n")


@pytest.mark.parametrize("argv", [[], ["--code", "S-68BC40", "--all-ids"]])
def test_needs_exactly_one_mode(argv, capsys):
    with pytest.raises(SystemExit):
        deid_lookup.main(argv)


def test_blank_code_is_refused_and_lists_nothing(tmp_path, capsys):
    m = _master(tmp_path, STANDARD)
    for blank in ("", "   "):
        code, out, err = _run(capsys, "--code", blank, "--master", str(m))
        assert code == 2 and out == ""
        assert "isn't shaped like a de-id code" in err


def test_a_name_in_the_code_column_cannot_become_a_lookup(tmp_path, capsys):
    text = ("deid_code,user_id,sortable_name,withdrawn\n"
            "Zzfake Ann,900001,S-AAAAAA,0\n"
            "S-1A2B3C,900004,x,1\n")
    m = _master(tmp_path, text)
    code, out, err = _run(capsys, "--code", "zzfake ann", "--master", str(m))
    assert code == 2 and out == "" and "zzfake" not in err.lower()
    code, out, err = _run(capsys, "--all-ids", "--master", str(m))
    assert out == "user_id,withdrawn\n900004,1\n" and "1 row(s)" in err


def test_two_rows_sharing_a_code_are_refused(tmp_path, capsys):
    text = ("deid_code,user_id,withdrawn\n"
            "S-AAAAAA,900001,0\nS-AAAAAA,900099,0\n")
    m = _master(tmp_path, text)
    code, out, err = _run(capsys, "--code", "S-AAAAAA", "--master", str(m))
    assert code == 2 and out == ""
    assert "2 students share the code S-AAAAAA" in err


def test_a_needed_column_named_twice_is_refused(tmp_path, capsys):
    text = "deid_code,user_id,user_id,withdrawn\nS-AAAAAA,900001,900002,0\n"
    m = _master(tmp_path, text)
    code, out, err = _run(capsys, "--all-ids", "--master", str(m))
    assert code == 2 and out == "" and "once each" in err


def test_a_directory_is_not_the_master(tmp_path, capsys):
    code, out, err = _run(capsys, "--all-ids", "--master", str(tmp_path))
    assert code == 2 and "isn't a file" in err


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as e:
        deid_lookup.main(["--version"])
    assert e.value.code == 0 and "canvas-toolbox" in capsys.readouterr().out
