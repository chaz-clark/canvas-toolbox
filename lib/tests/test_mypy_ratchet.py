import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "mypy_ratchet", Path(__file__).resolve().parents[2] / "scripts" / "mypy_ratchet.py")
mr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mr)


def test_parse_counts_and_strips_line_numbers():
    out = "lib/tools/a.py:3: error: Bad thing  [arg-type]\nlib/tools/a.py:9: error: Bad thing  [arg-type]\n"
    assert mr.parse(out)["lib/tools/a.py: [arg-type] Bad thing"] == 2


def test_parse_fails_on_unparseable_error_line():
    with pytest.raises(SystemExit):
        mr.parse("lib/tools/a.py:3: error: no code here\n")


def test_current_fails_closed_when_mypy_missing(monkeypatch):
    class R:
        returncode = 1  # what `python -m mypy` really returns when mypy is absent
        stdout = ""
        stderr = "/usr/bin/python: No module named mypy"
    monkeypatch.setattr(mr.subprocess, "run", lambda *a, **k: R())
    with pytest.raises(SystemExit):
        mr.current()


def test_current_fails_closed_on_unexpected_exit_code(monkeypatch):
    class R:
        returncode = 2
        stdout = ""
        stderr = "usage error"
    monkeypatch.setattr(mr.subprocess, "run", lambda *a, **k: R())
    with pytest.raises(SystemExit):
        mr.current()


def test_update_refuses_to_grow_baseline(tmp_path, monkeypatch):
    import collections
    base = tmp_path / "b.txt"
    base.write_text("a.py: [x] old\n")
    monkeypatch.setattr(mr, "BASELINE", base)
    monkeypatch.setattr(mr, "current", lambda: collections.Counter({"a.py: [x] old": 1, "b.py: [y] new": 1}))
    monkeypatch.setattr(mr.sys, "argv", ["r", "--update"])
    assert mr.main() == 1
    assert base.read_text() == "a.py: [x] old\n"


def _run_main(tmp_path, monkeypatch, base_text, cur, argv):
    import collections
    base = tmp_path / "b.txt"
    base.write_text(base_text)
    monkeypatch.setattr(mr, "BASELINE", base)
    monkeypatch.setattr(mr, "current", lambda: collections.Counter(cur))
    monkeypatch.setattr(mr.sys, "argv", argv)
    return mr.main(), base


def test_main_passes_when_equal(tmp_path, monkeypatch):
    rc, _ = _run_main(tmp_path, monkeypatch, "a.py: [x] old\n", {"a.py: [x] old": 1}, ["r"])
    assert rc == 0


def test_main_fails_on_new_error(tmp_path, monkeypatch):
    rc, _ = _run_main(tmp_path, monkeypatch, "a.py: [x] old\n",
                      {"a.py: [x] old": 1, "b.py: [y] new": 1}, ["r"])
    assert rc == 1


def test_update_shrinks_baseline(tmp_path, monkeypatch):
    rc, base = _run_main(tmp_path, monkeypatch, "a.py: [x] old\nb.py: [y] gone\n",
                         {"a.py: [x] old": 1}, ["r", "--update"])
    assert rc == 0
    assert base.read_text() == "a.py: [x] old\n"
