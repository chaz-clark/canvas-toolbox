#!/usr/bin/env python3
"""
deid_master_view.py — Show the de-id master in a window on the instructor's screen (#872).

The de-id master (grading/.deid_master.csv) pairs each student's de-id code with
their name, and is local only: the AI never reads it. When the instructor needs to
see who a code belongs to, or a student's code, this tool opens the master in a
window on their screen, read-only, with a search box (code, Canvas user ID or name).
The AI runs it; the instructor looks; the names never pass through the AI session.

WHAT IT PRINTS (nothing else, whatever the file holds)
  that the window opened, and that it was closed; or why it couldn't open. Never a
  row, a name, a code, a user ID or a path; a window error is one fixed line, never
  Tk's own message. The file is read in memory and nothing is written to disk.

The AI never takes a screenshot or reads the screen while the window is open.

COPYING (#882)
  The instructor can copy a row's Canvas user ID or de-id code: the Copy buttons,
  Cmd/Ctrl+C (the user ID) or a right-click menu. Only that value goes on the
  clipboard, never a name, and only when it's shaped like one (digits for a user ID,
  PREFIX-HEX for a code), so a row out of place can't put a name there.

USAGE (run it in the background: it waits until the instructor closes the window)
  uv run python lib/tools/deid_master_view.py
  uv run python lib/tools/deid_master_view.py --code S-68BC40     # opens filtered to that code
  uv run python lib/tools/deid_master_view.py --user-id 900003    # or to that user ID

EXIT CODES
  0  the window was shown and closed
  2  the master is missing or can't be read
  3  this computer can't show a window here, or the window hit a problem
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

from __toolbox_version__ import __version__

_DEFAULT_MASTER = Path("grading/.deid_master.csv")
_DIGITS = re.compile(r"^\d+$")
# What each copyable column may hold; nothing else is ever copied.
COPYABLE = {"user_id": _DIGITS, "deid_code": re.compile(r"^[A-Za-z0-9]+-[0-9A-Fa-f]+$")}
TITLE = "De-id master (local only, read-only)"


class MasterError(Exception):
    """The master can't be read. The message never holds a row."""


class NoWindow(Exception):
    """No window can be shown on this computer (no display, or no Tk)."""


def load(master: Path) -> tuple[list[str], list[list[str]]]:
    """(columns, rows) of the master, every row padded or cut to the columns."""
    if not master.exists():
        raise MasterError("The course's de-id master isn't there yet. "
                          "Build it with build_deid_master.py.")
    if not master.is_file():
        raise MasterError("That isn't a file, so it isn't the de-id master.")
    try:
        with master.open(encoding="utf-8-sig", newline="") as fh:
            table = list(csv.reader(fh))
    except OSError:
        raise MasterError("Couldn't open the course's de-id master.") from None
    except (csv.Error, UnicodeDecodeError):
        raise MasterError("The de-id master isn't a readable CSV file. "
                          "Rebuild it with build_deid_master.py --force.") from None
    if not table:
        raise MasterError("The de-id master is empty. "
                          "Rebuild it with build_deid_master.py --force.")
    columns = [(h or "").strip() or f"column {i + 1}" for i, h in enumerate(table[0])]
    rows = [(r + [""] * len(columns))[:len(columns)] for r in table[1:] if any(c.strip() for c in r)]
    return columns, rows


def matches(rows: list[list[str]], query: str) -> list[list[str]]:
    """The rows holding every word of `query` (any case), each in some cell."""
    words = query.casefold().split()
    return [r for r in rows if all(any(w in c.casefold() for c in r) for w in words)]


def copy_value(columns: list[str], row: list[str], column: str) -> str | None:
    """The row's value in `column` ("user_id" or "deid_code") when it is shaped like
    one, else None. The only thing the window ever puts on the clipboard."""
    if column not in COPYABLE or column not in columns:
        return None
    value = row[columns.index(column)].strip()
    return value if COPYABLE[column].match(value) else None


def show(columns: list[str], rows: list[list[str]], query: str, opened) -> None:
    """The window: a search box over a read-only table. Calls `opened()` once it is on
    screen, and returns when the instructor closes it. Raises NoWindow if it can't."""
    try:
        import tkinter as tk
        from tkinter import ttk
        root = tk.Tk()
    except Exception:                    # noqa: BLE001 — no Tk, or no display
        raise NoWindow() from None
    broke = []

    def failed(*_):                      # never Tk's traceback: it could hold a value
        broke.append(True)
        root.destroy()

    root.report_callback_exception = failed
    try:
        _build(root, tk, ttk, columns, rows, query, opened)
    except Exception:                    # noqa: BLE001 — a fixed line, never the error
        root.destroy()
        raise NoWindow() from None
    root.mainloop()
    if broke:
        raise NoWindow()


def _build(root, tk, ttk, columns, rows, query, opened) -> None:
    root.title(TITLE)
    root.geometry("900x520")
    frame = ttk.Frame(root, padding=8)
    frame.pack(fill="both", expand=True)
    top = ttk.Frame(frame)
    top.pack(fill="x")
    ttk.Label(top, text="Search (code, user ID or name):").pack(side="left")
    text = tk.StringVar(value=query)
    entry = ttk.Entry(top, textvariable=text, width=40)
    entry.pack(side="left", padx=6)
    count = ttk.Label(top)
    count.pack(side="left", padx=6)
    body = ttk.Frame(frame)
    body.pack(fill="both", expand=True, pady=(8, 0))
    tree = ttk.Treeview(body, columns=columns, show="headings")
    for c in columns:
        tree.heading(c, text=c)
        tree.column(c, width=150, stretch=True)
    bar = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    tree.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    shown: dict[str, list[str]] = {}     # row id -> its row, kept as text
    status = ttk.Label(frame)

    def copy(column: str, label: str) -> None:
        chosen = tree.selection() or ((tree.focus(),) if tree.focus() else ())
        if not chosen or chosen[0] not in shown:
            status.configure(text="Select a student's row first.")
            return
        value = copy_value(columns, shown[chosen[0]], column)
        if value is None:
            status.configure(text=f"That row has no {label} to copy; nothing was copied.")
            return
        root.clipboard_clear()
        root.clipboard_append(value)
        root.update()                      # hand it to the system clipboard now
        status.configure(text=f"Copied the {label}. Paste it where you need it.")

    copy_uid = lambda *_: copy("user_id", "user ID")        # noqa: E731
    copy_code = lambda *_: copy("deid_code", "de-id code")  # noqa: E731
    buttons = ttk.Frame(frame)
    buttons.pack(fill="x", pady=(8, 0))
    ttk.Button(buttons, text="Copy user ID", command=copy_uid).pack(side="left")
    ttk.Button(buttons, text="Copy de-id code", command=copy_code).pack(side="left", padx=6)
    status.pack(in_=buttons, side="left", padx=6)
    menu = tk.Menu(root, tearoff=0)
    menu.add_command(label="Copy user ID", command=copy_uid)
    menu.add_command(label="Copy de-id code", command=copy_code)

    def popup(event):
        row = tree.identify_row(event.y)
        if row:
            tree.selection_set(row)
        menu.tk_popup(event.x_root, event.y_root)

    mac = root.tk.call("tk", "windowingsystem") == "aqua"
    tree.bind("<Command-c>" if mac else "<Control-c>", copy_uid)
    for click in (("<Button-2>", "<Control-Button-1>") if mac else ("<Button-3>",)):
        tree.bind(click, popup)
    ttk.Label(frame, text="Read-only. Nothing here is sent anywhere. Copy puts only the "
                          "user ID or de-id code on the clipboard, never a name. Close "
                          "this window when you're done.").pack(fill="x", pady=(8, 0))

    def refresh(*_):
        tree.delete(*tree.get_children())
        shown.clear()
        found = matches(rows, text.get())
        for r in found:
            shown[tree.insert("", "end", values=r)] = r
        count.configure(text=f"{len(found)} of {len(rows)} students")

    text.trace_add("write", refresh)
    refresh()
    # In front of the AI tool's window, then an ordinary window again.
    root.lift()
    root.attributes("-topmost", True)
    root.after(800, lambda: root.attributes("-topmost", False))
    entry.focus_force()
    root.after(0, opened)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Show the de-id master in a read-only window on the instructor's "
                    "screen; prints nothing from it.")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    which = ap.add_mutually_exclusive_group()
    which.add_argument("--code", help="open filtered to this de-id code")
    which.add_argument("--user-id", help="open filtered to this Canvas user ID")
    ap.add_argument("--master", type=Path, default=_DEFAULT_MASTER,
                    help=f"the de-id master (default {_DEFAULT_MASTER})")
    args = ap.parse_args(argv)
    if args.user_id is not None and not _DIGITS.match(args.user_id.strip()):
        print("⛔ --user-id takes a Canvas user ID (digits). Nothing was shown.", file=sys.stderr)
        return 2
    query = (args.code or args.user_id or "").strip()
    try:
        columns, rows = load(args.master)
    except MasterError as e:
        print(f"⛔ {e} Nothing was shown.", file=sys.stderr)
        return 2

    def opened():
        print("Opened the de-id master in a window on the instructor's screen. It stays "
              "open until they close it.", flush=True)

    try:
        show(columns, rows, query, opened)
    except NoWindow:
        print("⛔ The window couldn't be shown, or hit a problem and closed (this computer "
              "may have no screen the toolkit can open one on). Nothing from the de-id master "
              "was shown here.", file=sys.stderr)
        return 3
    print("The window was closed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
