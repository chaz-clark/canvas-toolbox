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


def test_output_is_capped():
    out = gj._cell_text_outputs(_code("x", [{"output_type": "stream", "text": "a" * 5000}]))
    assert out == "a" * gj.MAX_OUTPUT_CHARS + "\n…(truncated)"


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

def _run(monkeypatch, tmp_path, files, names=None, extra=()):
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
