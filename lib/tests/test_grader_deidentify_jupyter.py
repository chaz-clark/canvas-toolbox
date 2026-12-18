"""Tier 1 unit tests — grader_deidentify_jupyter (FERPA de-id for .ipynb submissions).

Source: lib/tools/grader_deidentify_jupyter.py. All names are visibly fake
("Zelda Quixotic" (fake name)); every test runs in tmp_path.
"""
import json
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import pytest

import grader_deidentify_jupyter as gj
from grader_deidentify_databricks import key_for

FAKE = "Zelda Quixotic"  # fake name


def _nb(cells, metadata=None):
    return {"cells": cells, "metadata": metadata or {}, "nbformat": 4}


def _code(src, outputs=()):
    return {"cell_type": "code", "source": src, "outputs": list(outputs)}


def _md(src):
    return {"cell_type": "markdown", "source": src}


# ---------------------------------------------------------------------------
# extract_cells / outputs
# ---------------------------------------------------------------------------

def test_source_list_is_joined_and_order_kept():
    cells = gj.extract_cells(_nb([_md(["# Title\n", "intro"]), _code("x = 1")]))
    assert cells == [{"type": "markdown", "source": "# Title\nintro", "output": ""},
                     {"type": "code", "source": "x = 1", "output": ""}]


def test_empty_code_cells_are_dropped():
    assert gj.extract_cells(_nb([_code(""), _code(["  \n"]), _code("y")])) == [
        {"type": "code", "source": "y", "output": ""}]


def test_markdown_outputs_are_never_read():
    md = {"cell_type": "markdown", "source": "m", "outputs": [{"output_type": "stream", "text": "leak"}]}
    assert gj.extract_cells(_nb([md]))[0]["output"] == ""


def test_text_outputs_kept_images_and_html_dropped():
    out = gj._cell_text_outputs(_code("x", [
        {"output_type": "stream", "text": ["hello\n", "world"]},
        {"output_type": "execute_result", "data": {"text/plain": "42", "text/html": "<b>42</b>"}},
        {"output_type": "display_data", "data": {"image/png": "iVBORw0KGgo="}},
    ]))
    assert out == "hello\nworld\n42"
    assert "iVBOR" not in out and "<b>" not in out


def test_error_output_includes_name_value_and_traceback():
    out = gj._cell_text_outputs(_code("x", [
        {"output_type": "error", "ename": "ValueError", "evalue": "bad", "traceback": ["line 1", "line 2"]}]))
    assert out == "[error] ValueError: bad\nline 1\nline 2"


def test_extracted_output_is_not_cut_at_the_final_cap_so_scrub_sees_past_it():
    # The final cap is applied in main() AFTER scrub (see test_main_caps_after_scrub...).
    out = gj._cell_text_outputs(_code("x", [{"output_type": "stream", "text": "a" * 5000}]))
    assert out == "a" * 5000


def test_extracted_output_keeps_a_scrub_window_far_past_the_final_cap():
    # A giant dump is cut to the scrub window first so the scrub stays fast; that cut
    # lies far past the final cap, so anything it splits is thrown away anyway.
    assert gj.SCRUB_WINDOW_CHARS > 10 * gj.MAX_OUTPUT_CHARS
    big = "a" * (gj.SCRUB_WINDOW_CHARS + 5000)
    out = gj._cell_text_outputs(_code("x", [{"output_type": "stream", "text": big}]))
    assert len(out) == gj.SCRUB_WINDOW_CHARS


def test_cap_output_trims_and_marks():
    assert gj.cap_output("a" * 5000, gj.MAX_OUTPUT_CHARS) == "a" * gj.MAX_OUTPUT_CHARS + "\n…(truncated)"
    assert gj.cap_output("short", gj.MAX_OUTPUT_CHARS) == "short"


# ---------------------------------------------------------------------------
# build_scrub_terms / scrub
# ---------------------------------------------------------------------------

def test_terms_harvest_metadata_email_and_userpath_longest_first():
    nb = _nb([], metadata={"author": "zq@example.edu", "kernelspec": {"path": "/Users/zquix/env"}})
    terms = gj.build_scrub_terms("TEST_123", "", nb, [FAKE])
    assert {"zq@example.edu", "/Users/zquix", FAKE, "Zelda", "Quixotic"} <= set(terms)
    assert [len(t) for t in terms] == sorted((len(t) for t in terms), reverse=True)


def test_terms_split_legacy_filename_only_when_both_halves_in_body():
    terms = gj.build_scrub_terms("zeldaquixotic_123_456_hw", "by zelda and quixotic", _nb([]), [])
    assert {"zeldaquixotic", "zelda", "quixotic"} <= set(terms)
    terms = gj.build_scrub_terms("zeldaquixotic_123_456_hw", "nothing here", _nb([]), [])
    assert "zelda" not in terms


@pytest.mark.parametrize("stem", ["untitled_1", "abc_1", "notebook_2"])
def test_terms_ignore_generic_or_short_filename_tokens(stem):
    assert gj.build_scrub_terms(stem, "", _nb([]), []) == []


def test_scrub_is_word_bounded_and_counts():
    text, n = gj.scrub("Zelda wrote this; Zeldas and Quixotically are fine.", ["Zelda", "Quixotic"])
    assert text == "[REDACTED] wrote this; Zeldas and Quixotically are fine."
    assert n == 1


def test_scrub_redacts_email_userpath_and_secrets_without_terms():
    text, n = gj.scrub('see /Users/zq/x and zq@example.edu\napi_key = "abc123def456ghi"', [])
    assert "/Users/zq" not in text and "zq@example.edu" not in text and "abc123def456ghi" not in text
    assert n >= 3


# ---------------------------------------------------------------------------
# main — end to end in a tmp folder
# ---------------------------------------------------------------------------

def _run(monkeypatch, tmp_path, files, names="Fakey Notinthefiles\n", extra=()):
    # the tool needs a known-names list; these tests pass a fake one by default
    raw, out, mp = tmp_path / "raw", tmp_path / "deid", tmp_path / ".keymap.json"
    raw.mkdir()
    for name, content in files.items():
        (raw / name).write_text(content if isinstance(content, str) else json.dumps(content),
                                encoding="utf-8")
    argv = ["x", "--in", str(raw), "--out", str(out), "--map", str(mp), "--prefix", "HW1", *extra]
    if names is not None:
        nf = tmp_path / ".known_names.txt"
        nf.write_text(names, encoding="utf-8")
        argv += ["--names", str(nf)]
    monkeypatch.setattr(sys, "argv", argv)
    return gj.main(), out, mp


def test_main_writes_scrubbed_markdown_and_keymap(monkeypatch, tmp_path, capsys):
    nb = _nb([_md(f"# HW by {FAKE}"), _code("print('hi')", [{"output_type": "stream", "text": "hi Zelda"}])],
             metadata={"kernelspec": {"path": "/Users/zquix/k"}, "author": "zq@example.edu"})
    rc, out, mp = _run(monkeypatch, tmp_path, {"hw_900001.ipynb": nb}, names=f"# roster\n{FAKE}\n")
    key = key_for("hw_900001.ipynb", "HW1")

    assert rc == 0
    md = (out / f"{key}.md").read_text(encoding="utf-8")
    assert md == (f"# Submission {key}\n\n_Source: Jupyter notebook (2 cells)_\n\n"
                  "### Cell 1 (markdown)\n```\n# HW by [REDACTED]\n```\n\n"
                  "### Cell 2 (code)\n```python\nprint('hi')\n```\n\n_Output:_\n```\nhi [REDACTED]\n```\n")
    # notebook metadata never reaches the de-identified file
    assert "zquix" not in md and "example.edu" not in md
    keymap = json.loads(mp.read_text(encoding="utf-8"))
    assert keymap["map"] == {key: "hw_900001.ipynb"}
    assert "FERPA" in keymap["_warning"]
    console = capsys.readouterr()
    assert "Zelda" not in console.out + console.err
    assert f"{key}: 2 cells, 2 redactions" in console.out


def test_main_skips_invalid_and_empty_notebooks_with_exit_2(monkeypatch, tmp_path, capsys):
    rc, out, mp = _run(monkeypatch, tmp_path, {
        "zeldaquixotic_bad.ipynb": "{not json",
        "empty.ipynb": _nb([_code("")]),
        "good.ipynb": _nb([_code("x=1")]),
    })
    assert rc == 2
    assert sorted(p.name for p in out.glob("*.md")) == [f"{key_for('good.ipynb', 'HW1')}.md"]
    assert list(json.loads(mp.read_text())["map"].values()) == ["good.ipynb"]
    console = capsys.readouterr().out
    assert "invalid JSON" in console and "no non-empty cells" in console
    assert "zeldaquixotic" not in console  # filenames carry names; only keys are printed


def test_main_no_notebooks_returns_1(monkeypatch, tmp_path):
    rc, _, _ = _run(monkeypatch, tmp_path, {"notes.txt": "x"})
    assert rc == 1


def test_main_requires_paths_or_challenge_dir(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["x", "--prefix", "HW1"])
    assert gj.main() == 1


def test_main_keeps_existing_keymap_entries(monkeypatch, tmp_path):
    (tmp_path / ".keymap.json").write_text(json.dumps({"map": {"HW1-OLD": "old.ipynb"}}))
    rc, _, mp = _run(monkeypatch, tmp_path, {"new.ipynb": _nb([_code("x")])})
    assert rc == 0
    assert set(json.loads(mp.read_text())["map"]) == {"HW1-OLD", key_for("new.ipynb", "HW1")}


# ---------------------------------------------------------------------------
# BYU-311 — terminal colour codes and non-macOS home folders
# ---------------------------------------------------------------------------

def test_ansi_colour_codes_are_stripped_from_outputs():
    out = gj._cell_text_outputs(_code("x", [
        {"output_type": "stream", "text": "\x1b[1;32mok\x1b[0m"},
        {"output_type": "error", "ename": "\x1b[0;31mKeyError", "evalue": "\x1b[0mbad",
         "traceback": ["\x1b[0;31m---\x1b[0m", "\x1b[1;34mline\x1b[0m"]},
    ]))
    assert "\x1b" not in out
    assert out == "ok\n[error] KeyError: bad\n---\nline"


def test_main_redacts_roster_name_inside_coloured_traceback(monkeypatch, tmp_path):
    tb = [f"\x1b[0;31m{FAKE}\x1b[0m wrote this", f"\x1b[1;32mZelda\x1b[0m and \x1b[0mQuixotic"]
    nb = _nb([_code("raise KeyError", [
        {"output_type": "error", "ename": "KeyError", "evalue": f"\x1b[0m{FAKE}", "traceback": tb},
        {"output_type": "stream", "text": f"\x1b[0;31m{FAKE}\x1b[0m"},
    ])])
    rc, out, _ = _run(monkeypatch, tmp_path, {"hw_900002.ipynb": nb}, names=f"{FAKE}\n")
    assert rc == 0
    md = (out / f"{key_for('hw_900002.ipynb', 'HW1')}.md").read_text(encoding="utf-8")
    assert "zelda" not in md.lower() and "quixotic" not in md.lower()


def test_scrub_strips_ansi_before_matching_names():
    text, _ = gj.scrub(f"\x1b[0;31m{FAKE}\x1b[0m", [FAKE, "Zelda", "Quixotic"])
    assert text == "[REDACTED]"


@pytest.mark.parametrize("prefix", [
    "\x1b(B\x1b[m",   # tput sgr0: charset designation (nF escape) then reset
    "\x1b(B",
    "\x1b)0",
    "\x1b#8",
    "\x1bc",          # RIS (Fs escape), printed by `reset` / `tput reset`
    "\x1b7",          # DECSC (Fp escape)
    "\x1bP1$r0mq\x1b\\",  # DCS (DECRQSS reply) whose payload ends in a letter
    "\x1b_Gfoo\x1b\\",  # APC (terminal image data) whose payload ends in a letter
    "\x1bXabc\x07",   # SOS ended by BEL
    "\x1b^abc\x1b\\",  # PM
    "\x1b]0;abc\x1b[0m",  # OSC cut off by the next escape, payload ends in a letter
    "\x1bPabc\x1b[m",  # DCS cut off the same way (BYU-340)
    "\x1b]0;abc",      # OSC never terminated: runs to the end of the text
])
def test_scrub_strips_every_escape_shape_before_names(prefix):
    text, _ = gj.scrub(f"{prefix}{FAKE}", [FAKE, "Zelda", "Quixotic"])
    assert "zelda" not in text.lower() and "quixotic" not in text.lower()
    assert "\x1b" not in text


def test_scrub_keeps_a_latin1_byte_9b_and_still_catches_the_name():
    # A cp1252 "›" read as latin-1 is U+009B. It is not a colour code here; stripping
    # it as an 8-bit CSI would eat the name's first letter and miss the match (BYU-340).
    text, _ = gj.scrub(f"\x9b{FAKE}", [FAKE, "Zelda", "Quixotic"])
    assert "zelda" not in text.lower() and "quixotic" not in text.lower()
    assert "elda" not in text.lower()


@pytest.mark.parametrize("path", [
    "/Users/zquix/hw/a.py",
    "/home/zquix/hw/a.py",
    r"C:\Users\zquix\hw\a.py",
    "C:/Users/zquix/hw/a.py",
    r"c:\users\zquix\hw\a.py",
    r"D:\\Users\\zquix\\hw",  # JSON-escaped, as in notebook metadata
])
def test_scrub_redacts_home_folders_on_every_os(path):
    text, n = gj.scrub(f'File "{path}", line 3', [])
    assert "zquix" not in text
    assert n >= 1


@pytest.mark.parametrize("path", [
    r"C:\Users\Zelda Quixotic\hw\a.py",
    r"C:\\Users\\Zelda Quixotic\\hw",  # JSON-escaped, as in notebook metadata
    "C:/Users/Zelda Quixotic/hw/a.py",
])
def test_scrub_redacts_windows_home_folder_with_a_space(path):
    # Windows local accounts are often "<First> <Last>"; the whole folder name goes,
    # not just the part before the space (BYU-315). No roster, so only the path rule acts.
    text, n = gj.scrub(f'File "{path}", line 3', [])
    assert "zelda" not in text.lower() and "quixotic" not in text.lower()
    assert n >= 1
    assert "hw" in text  # the rest of the path is kept


@pytest.mark.parametrize("sep", [",", ";", ":", ")", "?"])
def test_windows_home_folder_at_the_end_of_a_path_keeps_the_rest_of_the_paragraph(sep):
    # A docx/txt paragraph is one line; the path rule must not take the prose after the
    # account folder with it (BYU-340).
    text, n = gj.scrub(f"I saved it in C:\\Users\\zquix{sep} then wrote my analysis.", [])
    assert "zquix" not in text
    assert n >= 1
    assert "then wrote my analysis." in text


def test_windows_home_folder_name_is_capped_at_64_characters():
    text, _ = gj.scrub("C:\\Users\\zquix " + "word " * 40, [])
    assert "zquix" not in text
    assert "word word" in text


def test_main_redacts_linux_and_windows_home_folders(monkeypatch, tmp_path):
    nb = _nb([_code("open(p)", [
        {"output_type": "error", "ename": "FileNotFoundError", "evalue": "/home/zquix/data.csv",
         "traceback": ["\x1b[0;32mFile \x1b[0m\x1b[0;32mC:\\Users\\zquix\\hw.py:3\x1b[0m"]},
    ])], metadata={"kernelspec": {"path": "C:\\Users\\zquix\\env"}})
    rc, out, _ = _run(monkeypatch, tmp_path, {"hw_900003.ipynb": nb})
    assert rc == 0
    md = (out / f"{key_for('hw_900003.ipynb', 'HW1')}.md").read_text(encoding="utf-8")
    assert "zquix" not in md


def test_main_caps_after_scrub_so_no_name_fragment_survives(monkeypatch, tmp_path):
    # The full name straddles the MAX_OUTPUT_CHARS boundary. Capping first used to
    # leave a fragment like "Zeld" that no longer matched the whole-word term.
    pad = "a " * ((gj.MAX_OUTPUT_CHARS - 3) // 2)
    text = pad + FAKE + " done\n" + "b" * 3000
    assert len(pad) < gj.MAX_OUTPUT_CHARS < len(pad) + len(FAKE)
    nb = _nb([_code("print(x)", [{"output_type": "stream", "text": text}])])
    rc, out, _ = _run(monkeypatch, tmp_path, {"hw_900001.ipynb": nb}, names=f"{FAKE}\n")
    md = (out / f"{key_for('hw_900001.ipynb', 'HW1')}.md").read_text(encoding="utf-8")
    assert rc == 0
    assert "…(truncated)" in md
    assert "Zel" not in md and "Quix" not in md
    assert "[RED" in md  # the redaction marker itself is what straddles the cap now


# ---------------------------------------------------------------------------
# Databricks adapter — the same cap-after-scrub order (shared helpers live there)
# ---------------------------------------------------------------------------

def _dbx_html(commands):
    import base64
    import urllib.parse
    model = json.dumps({"commands": commands})
    enc = base64.b64encode(urllib.parse.quote(model).encode()).decode()
    return f"<script>var __DATABRICKS_NOTEBOOK_MODEL = '{enc}';</script>"


def _run_dbx(monkeypatch, tmp_path, html):
    import grader_deidentify_databricks as dbx
    raw, out, mp, nf = (tmp_path / "raw", tmp_path / "out", tmp_path / "m.json", tmp_path / "n.txt")
    raw.mkdir()
    (raw / "hw_900001.html").write_text(html, encoding="utf-8")
    nf.write_text(f"{FAKE}\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["x", "--in", str(raw), "--out", str(out), "--map", str(mp),
                                      "--prefix", "HW1", "--names", str(nf)])
    rc = dbx.main()
    return rc, (out / f"{key_for('hw_900001.html', 'HW1')}.md").read_text(encoding="utf-8")


def test_databricks_main_caps_result_after_scrub(monkeypatch, tmp_path):
    import grader_deidentify_databricks as dbx
    pad = "a " * ((dbx.MAX_RESULT_CHARS - 3) // 2)
    data = pad + FAKE + " done " + "b" * 3000
    rc, md = _run_dbx(monkeypatch, tmp_path, _dbx_html(
        [{"position": 1, "command": "display(df)", "results": {"data": data}}]))
    assert rc == 0
    assert "…(truncated)" in md
    assert "Zel" not in md and "Quix" not in md
    assert "[RED" in md  # the redaction marker itself is what straddles the cap now
