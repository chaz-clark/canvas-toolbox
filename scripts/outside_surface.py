#!/usr/bin/env python3
"""What programs outside the toolkit rely on, pinned, and what changed since a release (#1052).

The list is `lib/tests/data/outside_surface.json`: each tool file with its flags and exit
codes, each tool's entry in the agent packages, and the knowledge files with their headings.
It's read from the code as text; nothing is run.

    uv run python scripts/outside_surface.py --write
        Add what's new to the list. Stops if something in the list is gone: keep the old
        name working. A removal needs its own spec, and is then edited in the list by hand.
    uv run python scripts/outside_surface.py --since v2.44.6
        Print, as JSON, what was added, removed or reworded since that version. Each GitHub
        release carries this as `surface-changes.json`.

Exit codes are the numbers `main()` returns and the ones in exits; one worked out while
running isn't seen.
"""
from __future__ import annotations

import argparse
import ast
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PINNED = ROOT / "lib" / "tests" / "data" / "outside_surface.json"
PARTS = ("lib/tools", "agent-packages", "lib/agents/knowledge")
PROSE = {"summary", "canvas_route_why", "description"}  # wording, listed as messages


def _name(call: ast.Call) -> str:
    return getattr(call.func, "attr", None) or getattr(call.func, "id", "")


def _calls(tree: ast.AST) -> list[ast.Call]:
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call)]


def _flags(tree: ast.AST) -> set[str]:
    return {a.value for c in _calls(tree) if _name(c) == "add_argument" for a in c.args
            if isinstance(a, ast.Constant) and isinstance(a.value, str)}


def _exit_codes(tree: ast.AST) -> set[int]:
    functions = {f.name: f for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)}
    seen: set[str] = set()

    def returned(name: str) -> set[int]:
        if name in seen or name not in functions:
            return set()
        seen.add(name)
        f = functions[name]
        return set().union(*(numbers(n.value, f) for n in ast.walk(f) if isinstance(n, ast.Return)))

    def numbers(node: ast.AST | None, inside: ast.AST) -> set[int]:
        """0 and 2 in `return 2 if bad else 0`, also through a variable or another function here."""
        if isinstance(node, ast.IfExp):
            return numbers(node.body, inside) | numbers(node.orelse, inside)
        if isinstance(node, ast.BoolOp):
            return set().union(*(numbers(v, inside) for v in node.values))
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return {node.value}
        if isinstance(node, ast.Call):
            return returned(_name(node))
        if isinstance(node, ast.Name):
            return {v.value for n in ast.walk(inside) if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == node.id for t in n.targets)
                    for v in [n.value] if isinstance(v, ast.Constant) and type(v.value) is int}
        return set()

    exits = (numbers(c.args[0], tree) for c in _calls(tree)
             if _name(c) in ("exit", "SystemExit", "_exit") and c.args)
    return set().union(*exits, returned("main"))


def _messages(tree: ast.AST) -> set[str]:
    """What a tool prints, with {} where a value goes, and sentences kept in constants."""
    out = set()
    for n in getattr(tree, "body", []):
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id.isupper():
            out |= {v.value for v in ast.walk(n.value) if isinstance(v, ast.Constant)
                    and isinstance(v.value, str) and len(v.value.split()) > 3}
    for c in _calls(tree):
        if _name(c) in ("print", "exit", "SystemExit", "error") or ast.unparse(c.func).endswith("stderr.write"):
            for a in c.args:
                if isinstance(a, ast.JoinedStr):
                    text = "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in a.values)
                elif isinstance(a, ast.Constant) and isinstance(a.value, str):
                    text = a.value
                else:
                    continue
                if re.search(r"[A-Za-z]{2}", text):
                    out.add(text)
    return out


def surface(root: Path) -> dict:
    trees = {p.name: ast.parse(p.read_text(encoding="utf-8")) for p in sorted((root / "lib/tools").glob("*.py"))}
    shared = {f.name: _flags(f) for name, tree in trees.items() if name.startswith("_")
              for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and _flags(f)}
    tools, messages = {}, {}
    for name, tree in trees.items():
        messages[name] = sorted(_messages(tree))
        if name.startswith("_"):
            continue
        flags = _flags(tree).union(*(shared[_name(c)] for c in _calls(tree) if _name(c) in shared))
        tools[name] = {"flags": sorted(flags), "exit_codes": sorted(_exit_codes(tree))}
    packages = {}
    for p in sorted((root / "agent-packages").glob("*/manifest.yaml")):
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        entries = data.pop("tools", [])
        packages[p.parent.name] = {
            "fields": sorted(data),
            "tools": {t["id"]: {k: v for k, v in t.items() if k not in PROSE} | {"fields": sorted(t)}
                      for t in entries}}
        messages[f"{p.parent.name} package"] = sorted(t[k] for t in entries for k in PROSE if k in t)
    knowledge = {}
    for p in sorted((root / "lib/agents/knowledge").glob("*.md")):
        text = re.sub(r"(?ms)^```.*?^```", "", p.read_text(encoding="utf-8"))
        knowledge[p.name] = sorted(set(re.findall(r"(?m)^#{1,3} +(.+?)\s*$", text)))
    return {"tools": tools, "packages": packages, "knowledge": knowledge, "messages": messages}


def flat(value: object, at: str = "") -> set[str]:
    """One line per pinned thing, such as `tools/canvas_sync.py/flags: --update`."""
    if isinstance(value, dict):
        return {at}.union(*(flat(v, f"{at}/{k}" if at else str(k)) for k, v in value.items())) - {""}
    if isinstance(value, list):
        return {f"{at}: {v}" for v in value}
    return {f"{at}: {value}"}


def at_version(ref: str) -> dict:
    data = subprocess.run(["git", "-C", str(ROOT), "archive", ref, *PARTS], capture_output=True, check=True).stdout
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(tmp, filter="data")
        return surface(Path(tmp))


def changes(old: dict, new: dict) -> dict:
    before, after = flat({k: v for k, v in old.items() if k != "messages"}), \
        flat({k: v for k, v in new.items() if k != "messages"})
    said = {}
    for name in sorted(old["messages"].keys() | new["messages"].keys()):
        was, now = set(old["messages"].get(name, [])), set(new["messages"].get(name, []))
        if was != now:
            said[name] = {"added": sorted(now - was), "removed": sorted(was - now)}
    return {"added": sorted(after - before), "removed": sorted(before - after), "messages": said}


def missing(pinned: dict, now: dict) -> list[str]:
    return sorted(flat(pinned) - flat(now))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0], allow_abbrev=False)
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--write", action="store_true", help="add what's new to the list")
    what.add_argument("--since", metavar="VERSION", help="print what changed since this tag, as JSON")
    a = p.parse_args(argv)
    now = surface(ROOT)
    if a.since:
        print(json.dumps({"since": a.since, **changes(at_version(a.since), now)}, indent=1, ensure_ascii=False))
        return 0
    now.pop("messages")
    if PINNED.is_file() and (gone := missing(json.loads(PINNED.read_text(encoding="utf-8")), now)):
        print("Stopped: programs outside the toolkit rely on these, and they're gone:", *gone, sep="\n  ",
              file=sys.stderr)
        return 1
    PINNED.parent.mkdir(exist_ok=True)
    PINNED.write_text(json.dumps(now, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
