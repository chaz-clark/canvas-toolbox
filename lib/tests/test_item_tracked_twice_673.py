"""Tests — one Canvas item tracked twice is updated cleanly (#673).

An assignment in two modules is tracked twice: two local copies with the same
canvas_id. Since #646 an update checks each copy against the version recorded for
it, so after sending copy 1, copy 2 looked "changed in Canvas" (by this run's own
send) and was left alone, and stayed marked as changed. Now the version recorded
after a send is shared with every copy of the same item, as it was for pages.
"""
import json
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import canvas_sync as cs  # noqa: E402

REFRESHED = '{"name": "Essay (fake)", "lock_at": null}'


def _copy(tmp_path, folder, text, **meta):
    f = tmp_path / folder / "w03-essay.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    return str(f), {"type": "Assignment", "canvas_id": 42, "hash": "refreshed",
                    "canvas_hash": cs._text_hash(REFRESHED), **meta}


def _update(monkeypatch, tmp_path, capsys, files, kind="Assignment", canvas_now=REFRESHED,
            refuse=False):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cs, "_UNSURE", [])
    canvas = {"text": canvas_now}
    saved, sends = {}, []
    monkeypatch.setattr(cs, "_canvas_text", lambda k, meta: canvas["text"])
    monkeypatch.setattr(cs, "_check_env", lambda: None)
    monkeypatch.setattr(cs, "_load_index", lambda: {"files": files})
    monkeypatch.setattr(cs, "_save_index", lambda i: saved.update(json.loads(json.dumps(i))))
    monkeypatch.setattr(cs, "_log_push", lambda *a, **k: None)

    def send(path, meta):
        sends.append(str(path))
        if refuse:
            return False                                              # nothing lands
        canvas["text"] = Path(path).read_text(encoding="utf-8") + " "   # Canvas tidies
        return True
    monkeypatch.setattr(cs, f"_push_{kind.lower()}", send)
    monkeypatch.setenv("CANVAS_SYNC_NO_PROMPT", "test")
    cs.cmd_push(None)
    return capsys.readouterr().out, saved, sends


EDITED = '{"name": "Essay (fake)", "lock_at": "2026-12-10T06:59:00Z"}'


def test_both_copies_of_an_assignment_are_sent_and_nothing_stays_changed(monkeypatch, tmp_path, capsys):
    a, ma = _copy(tmp_path, "week-03", EDITED)
    b, mb = _copy(tmp_path, "unit-a", EDITED)
    out, saved, sends = _update(monkeypatch, tmp_path, capsys, {a: ma, b: mb})
    assert sends == [a, b] and "changed in Canvas" not in out
    assert "Updated 2/2 files in Canvas." in out
    now = cs._text_hash(EDITED + " ")
    assert [saved["files"][f]["canvas_hash"] for f in (a, b)] == [now, now]
    assert [saved["files"][f]["hash"] for f in (a, b)] == [cs._file_hash(Path(a)), cs._file_hash(Path(b))]


def test_an_untouched_copy_learns_the_new_version_too(monkeypatch, tmp_path, capsys):
    a, ma = _copy(tmp_path, "week-03", EDITED)
    b, mb = _copy(tmp_path, "unit-a", REFRESHED)
    mb["hash"] = cs._file_hash(Path(b))                 # not edited: not sent
    _, saved, sends = _update(monkeypatch, tmp_path, capsys, {a: ma, b: mb})
    assert sends == [a]
    assert saved["files"][b]["canvas_hash"] == cs._text_hash(EDITED + " ")


def test_another_assignment_is_not_touched(monkeypatch, tmp_path, capsys):
    a, ma = _copy(tmp_path, "week-03", EDITED)
    b, mb = _copy(tmp_path, "unit-a", REFRESHED, canvas_id=43)
    mb["hash"] = cs._file_hash(Path(b))
    _, saved, _ = _update(monkeypatch, tmp_path, capsys, {a: ma, b: mb})
    assert saved["files"][b]["canvas_hash"] == cs._text_hash(REFRESHED)


def test_a_change_made_in_canvas_is_still_caught_after_a_refused_unchecked_send(
        monkeypatch, tmp_path, capsys):
    # Copy 1 has no recorded version (sent unchecked); Canvas refuses it. Someone else
    # changed the assignment in Canvas: copy 2 must not take that as its version.
    a, ma = _copy(tmp_path, "week-03", EDITED)
    del ma["canvas_hash"]
    b, mb = _copy(tmp_path, "unit-a", EDITED)
    out, saved, sends = _update(monkeypatch, tmp_path, capsys, {a: ma, b: mb},
                                canvas_now='{"name": "Essay, edited in Canvas (fake)"}', refuse=True)
    assert sends == [a] and "changed in Canvas" in out
    assert saved["files"][b]["canvas_hash"] == cs._text_hash(REFRESHED)
