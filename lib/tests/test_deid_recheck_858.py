"""#858 (part 2): the toolkit update checks every grading folder's de-identified copies
once the way names are removed has changed, counts only, and on a yes de-identifies
just the flagged copies again from their downloads, with the same de-id keys."""
from __future__ import annotations

import ast
import hashlib
import inspect
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import deid_recheck as dr  # noqa: E402
import grader_deidentify_databricks as scrub_src  # noqa: E402
import grader_deidentify_text as text_src  # noqa: E402
import grader_name_leak_check as lc  # noqa: E402

# Visibly fake login and names (fake names).
LOGIN = "zzfakelogin"
LEAKY = f"Traceback: C:\\Users\\{LOGIN}\\work\\lab.py line 3\nresult = 42\n"
CLEAN = "Traceback: C:\\Users\\[REDACTED]\\work\\lab.py line 3\nresult = 42\n"
TOOLS = Path(__file__).resolve().parents[1] / "tools"


def _key(fname: str, prefix: str = "A1") -> str:
    return f"{prefix}-{hashlib.sha256(fname.encode()).hexdigest()[:6].upper()}"


def _folder(root: Path, name: str, files: dict[str, tuple[str, str]], prefix="A1",
            raw=True) -> Path:
    """grading/<name>/ with raw downloads, de-id copies and a key map.
    files: {raw filename: (raw text, de-id copy text)}."""
    cd = root / "grading" / name
    (cd / "submissions_deid").mkdir(parents=True)
    (cd / "submissions_raw").mkdir()
    keymap = {}
    for fname, (raw_text, deid_text) in files.items():
        key = _key(fname, prefix)
        keymap[key] = fname
        if raw:
            (cd / "submissions_raw" / fname).write_text(raw_text, encoding="utf-8")
        (cd / "submissions_deid" / f"{key}.md").write_text(deid_text, encoding="utf-8")
    (cd / ".keymap.json").write_text(json.dumps({"map": keymap}), encoding="utf-8")
    (cd / ".known_names.txt").write_text("Zzfake Ann\n", encoding="utf-8")
    return cd


def test_flagged_keys_counts_a_login_left_in_a_path(tmp_path):
    cd = _folder(tmp_path, "lab1", {"a1_900001.txt": (LEAKY, LEAKY),
                                     "a1_900002.txt": (CLEAN, CLEAN)})
    assert lc.flagged_keys(cd) == ({_key("a1_900001.txt")}, 2)


def test_a_greeting_hit_is_not_counted(tmp_path):
    # De-identifying again doesn't remove it, so offering that would be pointless.
    cd = _folder(tmp_path, "lab1", {"a1_900001.txt": ("Hi Zzqbert,\n", "Hi Zzqbert,\n")})
    assert lc.flagged_keys(cd) == (set(), 1)


def test_check_and_summary_print_counts_only(tmp_path, capsys):
    _folder(tmp_path, "lab1", {"a1_900001.txt": (LEAKY, LEAKY)})
    _folder(tmp_path, "zzfake_ann_makeup", {"a1_900003.txt": (LEAKY, LEAKY),
                                            "a1_900004.txt": (LEAKY, LEAKY)})
    _folder(tmp_path, "lab3", {"a1_900005.txt": (CLEAN, CLEAN)})
    flagged = dr.check(tmp_path)
    assert sorted(len(k) for _, k in flagged) == [1, 2]
    assert dr.summary(flagged).startswith(
        "de-identified copies: 3 copies in 2 grading folders still hold")
    assert dr.main(["--course-root", str(tmp_path)]) == 2
    out = capsys.readouterr().out
    for leak in (LOGIN, "lab1", "zzfake", "Zzfake", "A1-"):
        assert leak not in out
    assert dr.due(tmp_path)  # a plain check records nothing


def test_update_checks_once_per_scrub_change(tmp_path):
    _folder(tmp_path, "lab1", {"a1_900001.txt": (LEAKY, LEAKY)})
    assert dr.due(tmp_path)
    preview = dr.for_update(tmp_path, apply=False)
    assert preview[0].startswith("de-identified copies: 1 copy in 1 grading folder")
    assert "--redo --apply" in preview[1]
    assert dr.due(tmp_path)  # a preview records nothing
    assert dr.for_update(tmp_path, apply=True) == preview
    assert not dr.due(tmp_path)
    assert dr.for_update(tmp_path, apply=True) == []
    (tmp_path / "grading" / dr.MARKER).write_text("2.30.0\n")
    assert dr.due(tmp_path)


def test_the_record_needs_no_git_folder(tmp_path):
    # A worktree's .git is a file; some folders have none. The record lives in grading/.
    _folder(tmp_path, "lab1", {"a1_900001.txt": (CLEAN, CLEAN)})
    dr.for_update(tmp_path, apply=True)
    assert not dr.due(tmp_path)


def test_update_says_nothing_without_copies(tmp_path):
    assert dr.for_update(tmp_path, apply=True) == []


def test_update_never_breaks_on_a_failed_check(tmp_path, monkeypatch):
    _folder(tmp_path, "lab1", {"a1_900001.txt": (LEAKY, LEAKY)})

    def boom(_root):
        raise OSError("/Users/zzfakelogin/grading/lab1")
    monkeypatch.setattr(dr, "folders", boom)
    lines = dr.for_update(tmp_path, apply=True)
    assert lines == ["de-identified copies: couldn't check them this time; the next "
                     "toolkit update tries again"]
    assert dr.due(tmp_path)


def test_the_tool_never_prints_an_error_report(tmp_path, monkeypatch, capsys):
    _folder(tmp_path, "zzfake_ann_makeup", {"a1_900001.txt": (LEAKY, LEAKY)})

    def boom(_root):
        raise PermissionError("/Users/zzfakelogin/grading/zzfake_ann_makeup/x.md")
    monkeypatch.setattr(dr, "check", boom)
    assert dr.main(["--course-root", str(tmp_path)]) == 2
    out = capsys.readouterr().out
    assert "zzfake" not in out and out.startswith("Couldn't finish:")


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs file modes")
def test_an_unreadable_copy_prints_no_path(tmp_path, capsys):
    cd = _folder(tmp_path, "zzfake_ann_makeup", {"a1_900001.txt": (LEAKY, LEAKY)})
    copy = cd / "submissions_deid" / f"{_key('a1_900001.txt')}.md"
    copy.chmod(0)
    try:
        assert dr.main(["--course-root", str(tmp_path)]) == 2
    finally:
        copy.chmod(0o644)
    out, err = capsys.readouterr()
    assert "zzfake" not in out + err


def test_apply_without_redo_changes_nothing(tmp_path, capsys):
    cd = _folder(tmp_path, "lab1", {"a1_900001.txt": (LEAKY, LEAKY)})
    assert dr.main(["--course-root", str(tmp_path), "--apply"]) == 2
    assert "works only with --redo" in capsys.readouterr().out
    assert lc.flagged_keys(cd)[0]


def test_redo_replaces_only_flagged_copies_and_keeps_keys(tmp_path, capsys):
    cd = _folder(tmp_path, "lab1", {"a1_900001.txt": (LEAKY, LEAKY),
                                    "a1_900002.txt": ("hello Zzbuddy\n", "hello [fixed by hand]\n")})
    keys_before = json.loads((cd / ".keymap.json").read_text())["map"]
    hand_fixed = cd / "submissions_deid" / f"{_key('a1_900002.txt')}.md"
    assert dr.plan(cd, {_key("a1_900001.txt")}) == dr.Plan(
        "A1", {"text": {_key("a1_900001.txt")}}, 0, 0)
    assert dr.main(["--course-root", str(tmp_path), "--redo"]) == 2  # preview
    assert lc.flagged_keys(cd)[0]  # nothing changed
    assert dr.main(["--course-root", str(tmp_path), "--redo", "--apply"]) == 0
    out = capsys.readouterr().out
    assert "De-identified 1 copy again, keeping its de-id keys; 0 still flagged." in out
    assert LOGIN not in out
    assert json.loads((cd / ".keymap.json").read_text())["map"] == keys_before
    assert hand_fixed.read_text() == "hello [fixed by hand]\n"  # kept
    remade = (cd / "submissions_deid" / f"{_key('a1_900001.txt')}.md").read_text()
    assert LOGIN not in remade
    assert lc.flagged_keys(cd)[0] == set()
    assert not (cd / dr._TMP).exists()
    assert not dr.due(tmp_path)


def test_a_reviewed_set_aside_copy_is_kept(tmp_path):
    cd = _folder(tmp_path, "essay", {"e_900001.txt": (LEAKY, LEAKY),
                                     "e_900002.txt": ("fine\n", "reviewed\n")})
    (cd / ".known_names.txt").unlink()
    dr.main(["--course-root", str(tmp_path), "--redo", "--apply"])
    assert (cd / "submissions_deid" / f"{_key('e_900002.txt')}.md").read_text() == "reviewed\n"


def test_share_link_folders_are_redone_with_the_text_adapter(tmp_path):
    # A followed share link adds an _external.md transcript and a fetch log.
    cd = _folder(tmp_path, "p2t1", {"p2_900001.html": (f"<p>{LEAKY}</p>", LEAKY),
                                    "p2_900001_external.md": (LEAKY, LEAKY)}, prefix="P2")
    (cd / "submissions_raw" / "_external_fetch_log.json").write_text("{}")
    keys = lc.flagged_keys(cd)[0]
    assert dr.plan(cd, keys) == dr.Plan("P2", {"text": keys}, 0, 0)
    assert dr.main(["--course-root", str(tmp_path), "--redo", "--apply"]) == 0
    assert lc.flagged_keys(cd)[0] == set()


def test_copies_that_cannot_be_redone_are_counted_by_reason_and_left(tmp_path, capsys):
    gone = _folder(tmp_path, "lab1", {"a1_900001.txt": (LEAKY, LEAKY)}, raw=False)
    odd = _folder(tmp_path, "lab2", {"a1_900002.zzz": (LEAKY, LEAKY)})
    assert dr.plan(gone, lc.flagged_keys(gone)[0]) == dr.Plan("A1", {}, 1, 0)
    assert dr.plan(odd, lc.flagged_keys(odd)[0]) == dr.Plan("A1", {}, 0, 1)
    assert dr.main(["--course-root", str(tmp_path), "--redo", "--apply"]) == 2
    out = capsys.readouterr().out
    assert "1 copy couldn't be de-identified again (the download is gone)" in out
    assert ("1 copy couldn't be de-identified again (no de-id tool reads the "
            "file type)") in out
    assert "2 copies still need a look" in out
    assert lc.flagged_keys(gone)[0]  # left as it was


def test_one_missing_download_does_not_hold_back_the_rest(tmp_path, capsys):
    # Field report: 52 flagged copies, 51 downloads, none redone (#858).
    cd = _folder(tmp_path, "lab1", {"a1_900001.txt": (LEAKY, LEAKY),
                                    "a1_900002.txt": (LEAKY, LEAKY)})
    (cd / "submissions_raw" / "a1_900002.txt").unlink()
    assert dr.main(["--course-root", str(tmp_path), "--redo", "--apply"]) == 2
    out = capsys.readouterr().out
    assert "De-identified 1 copy again, keeping its de-id keys; 0 still flagged." in out
    assert "1 copy couldn't be de-identified again (the download is gone)" in out
    assert "1 copy still needs a look" in out
    assert lc.flagged_keys(cd)[0] == {_key("a1_900002.txt")}


def test_each_format_adapter_redoes_its_own_copies(tmp_path):
    cd = _folder(tmp_path, "lab1", {"a1_900001.txt": (LEAKY, LEAKY),
                                    "a1_900002.md": (LEAKY, LEAKY),
                                    "a1_900003.pdf": (LEAKY, LEAKY)})
    p = dr.plan(cd, lc.flagged_keys(cd)[0])
    assert p.groups == {"text": {_key("a1_900001.txt"), _key("a1_900002.md")},
                        "pdf": {_key("a1_900003.pdf")}}
    dr.main(["--course-root", str(tmp_path), "--redo", "--apply"])
    # The text copies are remade; the fake .pdf isn't a PDF, so its copy is kept.
    assert lc.flagged_keys(cd)[0] == {_key("a1_900003.pdf")}


def test_a_piece_of_a_download_name_is_not_offered_for_a_redo(tmp_path, capsys):
    # Field report: every copy in a folder of old Canvas downloads stayed flagged after
    # a redo. Their name field held a hyphen and digit ("zzreflect-week2"); the check
    # split out "zzreflect", which de-identifying never removes (#858).
    fname = "zzreflect-week2_111_222_notes.txt"
    body = "My zzreflect on this week.\n"
    cd = _folder(tmp_path, "lab1", {fname: (body, body)})
    assert lc.flagged_keys(cd) == (set(), 1)
    # The name check itself still says it, for a look locally.
    keymap = json.loads((cd / ".keymap.json").read_text())["map"]
    said: list[str] = []
    c = lc.scan(keymap, cd / "submissions_deid", [], set(lc.DEFAULT_STOP), say=said.append)
    assert c["flagged"] == 1 and "possible name hit" in said[0]


def test_a_filename_word_copy_with_a_link_is_still_offered(tmp_path):
    fname = "zzreflect-week2_111_222_notes.txt"
    body = "My zzreflect: https://github.com/zzfakehandle/repo\n"
    cd = _folder(tmp_path, "lab1", {fname: (body, body)})
    assert lc.flagged_keys(cd)[0] == {_key(fname)}


def test_keys_that_cant_be_matched_are_counted(tmp_path, capsys):
    cd = _folder(tmp_path, "lab1", {"a1_900001.txt": (LEAKY, LEAKY)})
    km = json.loads((cd / ".keymap.json").read_text())
    km["map"][_key("a1_900009.txt", "B2")] = "a1_900009.txt"
    (cd / ".keymap.json").write_text(json.dumps(km))
    assert dr.main(["--course-root", str(tmp_path), "--redo", "--apply"]) == 2
    assert ("1 copy couldn't be de-identified again (the folder's de-id keys can't be "
            "matched to downloads)") in capsys.readouterr().out


def test_a_docx_filename_start_is_not_offered(tmp_path):
    # The docx format adapter doesn't remove it, so a redo couldn't clear it.
    fname = "zzfakeannzzsmith_111_222_notes.docx"
    cd = _folder(tmp_path, "lab1", {fname: ("x", "by zzfakeannzzsmith\n")})
    assert lc.flagged_keys(cd) == (set(), 1)


def test_the_filename_table_matches_the_format_adapters():
    # Poka-yoke: _FIELD_SKIPPED must say what each format adapter really skips.
    import re
    for tool, exts in (("text", (".txt", ".md", ".qmd")), ("jupyter", (".ipynb",)),
                       ("pdf", (".pdf",)), ("xlsx", (".xlsx",)), ("docx", (".docx",)),
                       ("databricks", ())):
        src = (TOOLS / f"grader_deidentify_{tool}.py").read_text(encoding="utf-8")
        m = re.search(r"name_field not in (\{[^}]*\})", src)
        skipped = frozenset(ast.literal_eval(m.group(1))) if m else None
        for ext in exts:
            assert lc._FIELD_SKIPPED[ext] == skipped, (tool, ext)
        if tool in ("text", "databricks"):
            assert skipped <= lc._FIELD_SKIPPED[".html"], tool


def test_a_whole_name_field_is_still_offered(tmp_path):
    # An old Canvas download's whole name field is what the de-id tools remove.
    fname = "zzfakeannzzsmith_111_222_notes.txt"
    body = "by zzfakeannzzsmith\n"
    cd = _folder(tmp_path, "lab1", {fname: (body, body)})
    assert lc.flagged_keys(cd)[0] == {_key(fname)}
    dr.main(["--course-root", str(tmp_path), "--redo", "--apply"])
    assert lc.flagged_keys(cd)[0] == set()


def test_a_copy_not_made_again_is_kept(tmp_path, capsys):
    cd = _folder(tmp_path, "lab1", {"a1_900001.txt": (LEAKY, LEAKY)})
    (cd / "submissions_raw" / "a1_900001.txt").write_text("")  # the adapter skips it
    assert dr.main(["--course-root", str(tmp_path), "--redo", "--apply"]) == 2
    out = capsys.readouterr().out
    assert "1 copy not made again, so kept as it was." in out
    assert LOGIN in (cd / "submissions_deid" / f"{_key('a1_900001.txt')}.md").read_text()


def test_keys_with_two_prefixes_are_not_redone(tmp_path):
    cd = _folder(tmp_path, "lab1", {"a1_900001.txt": (LEAKY, LEAKY)})
    km = json.loads((cd / ".keymap.json").read_text())
    km["map"][_key("a1_900009.txt", "B2")] = "a1_900009.txt"
    (cd / "submissions_raw" / "a1_900009.txt").write_text(CLEAN)
    (cd / ".keymap.json").write_text(json.dumps(km))
    assert dr.plan(cd, {_key("a1_900001.txt")}) == "its de-id keys don't share one prefix"


def test_scan_says_the_same_as_the_name_check(tmp_path):
    cd = _folder(tmp_path, "lab1", {"a1_900001.txt": (LEAKY, LEAKY)})
    keymap = json.loads((cd / ".keymap.json").read_text())["map"]
    said, kinds = [], {}
    c = lc.scan(keymap, cd / "submissions_deid", [], set(lc.DEFAULT_STOP),
                say=said.append, kinds=kinds)
    assert c["path"] == 1 and len(said) == 1 and LOGIN not in said[0]
    assert kinds == {_key("a1_900001.txt"): "path"}


# Poka-yoke: the way names are removed, pinned to SCRUB_VERSION. If this fails you
# changed it: bump deid_recheck.SCRUB_VERSION to the new toolkit version, so every
# course folder's next update checks its copies, then put the new fingerprint here.
SCRUB_FINGERPRINT = {"2.30.1": "44ebf9f16478e51d", "2.42.11": "c9bd4d7048a325ac",
                     "2.42.31": "14adcedeb61d04c9", "3.2.22": "4dc0bf6159511d49"}


def test_a_change_to_the_scrub_bumps_scrub_version():
    src = (scrub_src.USERPATH_RE.pattern + "\n" + scrub_src.HANDLE_URL_RE.pattern + "\n"
           + scrub_src.VERIFIER_RE.pattern + "\n" + inspect.getsource(scrub_src.redact_handle_urls)
           + inspect.getsource(scrub_src.name_aware_subn)
           + inspect.getsource(scrub_src._term_pattern) + inspect.getsource(scrub_src._plain)
           + inspect.getsource(scrub_src.name_parts) + scrub_src._LETTER
           + inspect.getsource(scrub_src._nfc) + inspect.getsource(scrub_src._keep)
           + scrub_src._UNSPACED.pattern + repr(sorted(scrub_src._FOLD.items()))
           + repr(sorted(scrub_src._COMMON_TWO))
           + inspect.getsource(scrub_src.expand_name_terms)
           + inspect.getsource(scrub_src.scrub)
           + text_src._AUTHOR_HEADING.pattern + text_src._AUTHOR_KEY.pattern  # the author (#1005)
           + inspect.getsource(text_src.redact_authors_html)
           + inspect.getsource(text_src.redact_author_lines))
    got = hashlib.sha256(src.encode()).hexdigest()[:16]
    assert SCRUB_FINGERPRINT.get(dr.SCRUB_VERSION) == got, (
        "The way names are removed changed: bump deid_recheck.SCRUB_VERSION and pin "
        f"the new fingerprint {got} for it in this test.")


def test_the_update_side_needs_only_the_standard_library():
    # cb_update runs under any Python (#560): what it imports at the top must be stdlib.
    ours = {p.stem for p in TOOLS.glob("*.py")}
    for mod in ("deid_recheck.py", "grader_name_leak_check.py",
                "grader_deidentify_databricks.py", "_challenge_dir_guard.py"):
        tree = ast.parse((TOOLS / mod).read_text(encoding="utf-8"))
        top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
        names = {a.name.split(".")[0] for n in top if isinstance(n, ast.Import)
                 for a in n.names}
        names |= {n.module.split(".")[0] for n in top
                  if isinstance(n, ast.ImportFrom) and n.module}
        assert names <= set(sys.stdlib_module_names) | {"__future__"} | ours, (mod, names)


def test_both_updates_call_it():
    for tool in ("cb_update.py", "cb_flatten.py"):
        assert "deid_recheck.for_update(" in (TOOLS / tool).read_text(encoding="utf-8")
