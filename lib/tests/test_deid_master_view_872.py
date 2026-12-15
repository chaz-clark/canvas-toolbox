"""#872: the de-id master shown in a window on the instructor's screen; nothing from
it reaches the tool's output, and the guard still blocks a shell read of it."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import deid_master_view as dmv  # noqa: E402
import grade_guardian as gg  # noqa: E402

# Visibly fake rows.
MASTER = ("deid_code,user_id,name,withdrawn\n"
          "S-68BC40,900003,\"Cole, Cid (fake name)\",0\n"
          "S-1A2B3C,900004,Dee Fakename,1\n"
          "S-99AA00,900005,Short\n")
SECRETS = ("S-68BC40", "900003", "Cid", "Cole", "S-1A2B3C", "900004", "Dee", "Fakename",
           "S-99AA00", "900005", "Short")


@pytest.fixture
def master(tmp_path):
    p = tmp_path / ".deid_master.csv"
    p.write_text(MASTER, encoding="utf-8")
    return p


def test_load_keeps_every_column_and_pads_a_short_row(master):
    columns, rows = dmv.load(master)
    assert columns == ["deid_code", "user_id", "name", "withdrawn"]
    assert rows[0] == ["S-68BC40", "900003", "Cole, Cid (fake name)", "0"]
    assert rows[2] == ["S-99AA00", "900005", "Short", ""]


def test_search_matches_every_word_in_any_cell(master):
    _, rows = dmv.load(master)
    assert [r[0] for r in dmv.matches(rows, "s-68bc40")] == ["S-68BC40"]
    assert [r[0] for r in dmv.matches(rows, "900004")] == ["S-1A2B3C"]
    assert [r[0] for r in dmv.matches(rows, "cid cole")] == ["S-68BC40"]
    assert len(dmv.matches(rows, "")) == 3 and dmv.matches(rows, "nobody") == []


@pytest.mark.parametrize("args", [[], ["--code", "S-68BC40"], ["--user-id", "900003"]])
def test_nothing_from_the_master_reaches_the_output(master, capsys, monkeypatch, args):
    seen = {}

    def fake_show(columns, rows, query, opened):
        seen.update(rows=rows, query=query)
        opened()
    monkeypatch.setattr(dmv, "show", fake_show)
    assert dmv.main([*args, "--master", str(master)]) == 0
    out, err = capsys.readouterr()
    assert "Opened the de-id master in a window" in out and "The window was closed." in out
    for s in SECRETS:
        assert s not in out + err
    assert len(seen["rows"]) == 3
    assert seen["query"] == (args[1] if args else "")


def test_no_window_says_so_and_shows_nothing(master, capsys, monkeypatch):
    def no_window(*a):
        raise dmv.NoWindow()
    monkeypatch.setattr(dmv, "show", no_window)
    assert dmv.main(["--master", str(master)]) == 3
    out, err = capsys.readouterr()
    assert "couldn't be shown" in err and "Opened" not in out
    for s in SECRETS:
        assert s not in out + err


def _stand_in_tk(monkeypatch, Tk):
    """A stand-in tkinter (CI's Python has no Tk): its own TclError, the given Tk, and
    a ttk whose widgets fail, so a build reaches only what the test allows."""
    import types
    tk = types.ModuleType("tkinter")
    tk.TclError = type("TclError", (Exception,), {})
    tk.Tk = Tk
    ttk = types.ModuleType("tkinter.ttk")
    ttk.Frame = lambda *a, **k: (_ for _ in ()).throw(tk.TclError("x"))
    tk.ttk = ttk
    monkeypatch.setitem(sys.modules, "tkinter", tk)
    monkeypatch.setitem(sys.modules, "tkinter.ttk", ttk)
    return tk


def test_without_a_display_show_raises_no_window(monkeypatch):
    def broken():
        raise tk.TclError("no display name")
    tk = _stand_in_tk(monkeypatch, broken)
    with pytest.raises(dmv.NoWindow):
        dmv.show(["a"], [["b"]], "", lambda: None)


@pytest.mark.parametrize("fail_in", ["build", "loop"])
def test_a_window_error_is_one_fixed_line(master, capsys, monkeypatch, fail_in):
    class Root:
        destroyed = False
        report_callback_exception = None

        def title(self, *_):
            if fail_in == "build":
                raise tk.TclError("bad value S-68BC40 Cid Cole")

        def destroy(self):
            Root.destroyed = True

        def mainloop(self):
            self.report_callback_exception(tk.TclError, tk.TclError("Cid Cole"), None)
    tk = _stand_in_tk(monkeypatch, Root)
    if fail_in == "loop":
        monkeypatch.setattr(dmv, "_build", lambda *a: None)
    assert dmv.main(["--master", str(master)]) == 3
    out, err = capsys.readouterr()
    assert Root.destroyed and "Nothing from the de-id master was shown here." in err
    for s in SECRETS:
        assert s not in out + err


@pytest.mark.parametrize("content", [None, "", b"\xff\xfe\x00bad"])
def test_a_master_it_cant_read_names_no_row(tmp_path, capsys, content):
    p = tmp_path / ".deid_master.csv"
    if isinstance(content, bytes):
        p.write_bytes(content)
    elif content is not None:
        p.write_text(content, encoding="utf-8")
    assert dmv.main(["--master", str(p)]) == 2
    err = capsys.readouterr().err
    assert "Nothing was shown." in err and str(tmp_path) not in err


def test_a_folder_isnt_the_master(tmp_path, capsys):
    assert dmv.main(["--master", str(tmp_path)]) == 2
    assert "isn't a file" in capsys.readouterr().err


def test_user_id_must_be_digits(master, capsys):
    assert dmv.main(["--user-id", "Cid Cole", "--master", str(master)]) == 2
    err = capsys.readouterr().err
    assert "digits" in err and "Cid" not in err


def test_the_guard_lets_the_tool_run_and_still_blocks_a_shell_read():
    for cmd in ("uv run python lib/tools/deid_master_view.py",
                "uv run python lib/tools/deid_master_view.py --code S-68BC40",
                "uv run python lib/tools/deid_master_view.py --master grading/.deid_master.csv"):
        assert gg.evaluate("Bash", {"command": cmd}) is None
        assert gg.ask_reason("Bash", {"command": cmd}) is None
    for cmd in ("cat grading/.deid_master.csv", "head grading/.deid_master.csv",
                "grep Cole grading/.deid_master.csv", "cut -d, -f3 grading/.deid_master.csv"):
        assert gg.evaluate("Bash", {"command": cmd})
    assert gg.evaluate("Read", {"file_path": "grading/.deid_master.csv"})


# --- #882: copy a user ID or de-id code, never a name ------------------------------

def test_copy_value_gives_only_a_user_id_or_code(master):
    columns, rows = dmv.load(master)
    assert dmv.copy_value(columns, rows[0], "user_id") == "900003"
    assert dmv.copy_value(columns, rows[0], "deid_code") == "S-68BC40"
    assert dmv.copy_value(columns, rows[0], "name") is None      # never a name


def test_a_row_out_of_place_copies_nothing():
    # A name where the user ID should be (a stray comma in a hand-edited file).
    columns = ["deid_code", "user_id", "name"]
    assert dmv.copy_value(columns, ["S-68BC40", "Cid Cole", "x"], "user_id") is None
    assert dmv.copy_value(columns, ["Cid Cole", "900003", "x"], "deid_code") is None
    assert dmv.copy_value(["code", "name"], ["S-68BC40", "Cid"], "user_id") is None


class _Clip:
    """A stand-in for the window's pieces the copy path touches."""

    def __init__(self):
        self.clipboard, self.status, self.binds, self.buttons = [], [], {}, {}


def _build_with_stand_ins(master, monkeypatch, mac):
    """Run the real _build with stand-in Tk widgets; return what it wired up."""
    clip = _Clip()

    class W:
        def __init__(self, *a, **k):
            self.k = k
            if "text" in k and "command" in k:
                clip.buttons[k["text"]] = k["command"]

        def __getattr__(self, name):
            return lambda *a, **k: None

    class Label(W):
        def configure(self, text="", **k):
            clip.status.append(text)

    class Tree(W):
        rows: list = []
        sel: tuple = ()

        def insert(self, *a, values=(), **k):
            Tree.rows.append(values)
            return f"I{len(Tree.rows)}"

        def get_children(self):
            return ()

        def selection(self):
            return Tree.sel

        def focus(self):
            return ""

        def bind(self, seq, fn):
            clip.binds[seq] = fn

    class Menu(W):
        def add_command(self, label, command):
            clip.buttons["menu: " + label] = command

    class Root(W):
        def __init__(self):
            self.tk = type("T", (), {"call": staticmethod(
                lambda *a: "aqua" if mac else "win32")})()

        def clipboard_clear(self):
            clip.clipboard.clear()

        def clipboard_append(self, v):
            clip.clipboard.append(v)

    import types
    tk = types.SimpleNamespace(StringVar=lambda value="": types.SimpleNamespace(
        get=lambda: value, trace_add=lambda *a: None), Menu=Menu)
    ttk = types.SimpleNamespace(Frame=W, Label=Label, Entry=W, Treeview=Tree,
                                Scrollbar=W, Button=W)
    columns, rows = dmv.load(master)
    dmv._build(Root(), tk, ttk, columns, rows, "", lambda: None)
    return clip, Tree


@pytest.mark.parametrize("mac", [True, False])
def test_the_window_copies_the_selected_rows_user_id_only(master, monkeypatch, mac):
    clip, Tree = _build_with_stand_ins(master, monkeypatch, mac)
    assert set(clip.buttons) == {"Copy user ID", "Copy de-id code",
                                 "menu: Copy user ID", "menu: Copy de-id code"}
    assert ("<Command-c>" if mac else "<Control-c>") in clip.binds
    clip.buttons["Copy user ID"]()
    assert clip.clipboard == [] and clip.status[-1] == "Select a student's row first."
    Tree.sel = ("I1",)
    clip.binds["<Command-c>" if mac else "<Control-c>"](None)
    assert clip.clipboard == ["900003"]
    clip.buttons["menu: Copy de-id code"]()
    assert clip.clipboard == ["S-68BC40"]
    for said in clip.status:
        for s in ("Cid", "Cole", "900003", "S-68BC40"):
            assert s not in said
