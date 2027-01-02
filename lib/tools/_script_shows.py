"""_script_shows.py: would running this Python script show a local-only file on the screen?

grade_guardian.py asks before the AI runs a script that isn't one of the toolkit's. It reads the
code and never runs it. A script is refused when it prints what it read from a local-only file as
it is (the file, whole lines or rows), or a column of names, emails, logins or comments, or the
Canvas token from `.env`. Counting rows, checking that a code is there, and printing codes, user
IDs, scores and totals pass, so a grading script still runs.

It goes through the script in order, as Python would, and keeps for each value what it knows:
whether it's the path of a local-only file, or what was read from one. Both sides of an `if` are
taken, and a loop is gone through twice. Like the rest of the safety hook, it catches an accident,
not a script made to hide what it does.
"""
from __future__ import annotations

import ast
import re
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import Any

_READS = {"open", "read_text", "read_bytes", "read", "readline", "readlines", "load", "loads", "safe_load", "read_csv",
          "read_json", "read_excel", "read_table", "DictReader", "reader", "dotenv_values", "FileInput", "input"}
_READS_ROWS = {"open", "readlines", "DictReader", "reader", "FileInput"}
_LISTS = {"glob", "iglob", "rglob", "iterdir", "listdir", "scandir", "walk"}
# What these give back says nothing about who is in the file.
_SAYS_LITTLE = {"len", "bool", "isinstance", "any", "all", "type", "hash", "sum", "id", "count", "index", "startswith", "endswith",
                "isdigit", "value_counts", "nunique", "mean", "median", "std", "describe", "tell", "close", "size", "duplicated",
                "isna", "isnull", "notna", "exists", "is_file", "is_dir", "stat", "getsize", "basename", "compile"}
_FACTS = {"shape", "columns", "dtypes", "size", "fieldnames", "line_num", "closed", "name", "stem", "suffix", "empty", "index"}
# These hand on what they're given. Any other function is taken to work something out from it.
_HANDS_ON = {"str", "repr", "list", "sorted", "tuple", "set", "dict", "join", "format", "dumps", "enumerate", "zip", "reversed",
             "next", "iter", "map", "filter", "pformat", "islice", "StringIO", "max", "min", "deepcopy", "DataFrame", "chain",
             "merge", "concat", "tabulate", "Panel", "Table", "Syntax", "Exception", "ValueError", "RuntimeError", "KeyError",
             "SystemExit", "dedent", "indent", "fill", "wrap", "asdict", "astuple", "sample", "choices", "nlargest", "nsmallest", "reduce",
             "finditer", "split", "sub", "format_map", "SimpleNamespace", "_make", "gather", "as_completed", "findall", "from_iterable", "from_dict", "OrderedDict"}
_KEEPS_ROWS = {"list", "sorted", "tuple", "set", "reversed", "iter", "filter", "islice", "chain", "deepcopy", "copy", "values"}
_ONLY_NUMBERS = re.compile(r"(?:\\d|\\\.|[\d+*?{},-]|\[[\d.,-]+\])+")      # what a pattern captures
_WAITS = {"run", "run_until_complete", "wait_for", "create_task", "ensure_future", "shield"}
_USES = {"map", "apply", "applymap", "transform", "agg", "to_thread", "submit", "run_in_executor", "imap", "starmap", "filter"}
_ADDS = {"append", "add", "update", "extend", "insert", "setdefault", "add_row", "add_column", "write", "appendleft"}
_SHOWS = {"print", "pprint", "display", "exit", "secho", "echo", "info", "warning", "error", "debug", "critical", "log", "exception"}
_RUNS = {"run", "Popen", "check_output", "check_call", "call", "system", "popen", "getoutput"}
_IDENTIFIES = re.compile(r"name|e-?mail|log_?in|^student$|^user$|first|last|surname|token|api_?key|secret|comment|body|text|"
                         r"^(?:line|row|content)s?$", re.IGNORECASE)
_A_SECRET = re.compile(r"token|secret|api_?key|password", re.IGNORECASE)
_IS_A_CODE = re.compile(r"(?:^|_)(?:code|key|id|uid|score|grade|points?|band|status|count|total)s?$", re.IGNORECASE)
_MOST_STEPS = 400_000


@dataclass(frozen=True)
class _Value:
    """What's known about one value in the script."""
    texts: tuple[str, ...] = ()          # what it may spell: a path, with * for what's known only when it runs
    file: bool = False                   # the path of a local-only file, or one of a folder's files that may be
    shows: bool = False                  # printing it shows what's in one
    settings: bool = False               # the computer's settings, or what's in `.env`
    given: bool = False                  # what the command gives the script
    screen: bool = False                 # writing to it is printing
    one: _Value | None = None            # each thing in it, when it holds many
    keys: _Value | None = None           # each key, when the script built it by key
    parts: tuple[tuple[str, _Value], ...] | None = None   # {"code": …}
    items: tuple[_Value, ...] | None = None               # (a, b)
    lists: tuple[tuple[str, str, bool], ...] = ()         # the (folder, pattern, inside too) it was found in
    by_code: bool = False                # what's in a keymap: its keys are codes
    does: str = ""                       # a function that isn't the script's own, such as print
    thing: _Thing | None = None          # one of the script's own functions, classes or objects

    def private(self) -> bool:
        return self.shows or any(v.private() for v in (self.one, self.keys) if v) or any(
            v.private() for v in self.items or ()) or any(v.private() for _, v in self.parts or ()) or bool(
            self.thing and self.thing.prints_fields and any(v.private() for v in self.thing.fields.values()))


@dataclass(eq=False)
class _Thing:
    code: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda | ast.ClassDef | None = None
    names: _Names | None = None
    fields: dict[str, _Value] = field(default_factory=dict)
    me: _Value | None = None             # the object a method belongs to
    prints_fields: bool = False          # a dataclass: printing it prints its fields


class _Names:
    def __init__(self, outer: _Names | None = None) -> None:
        self.outer = outer
        self.here: dict[str, _Value] = {}
        self.shared: set[str] = set()        # `global` names
        self.grown: set[str] = set()         # names something was added to

    def get(self, name: str) -> _Value | None:
        return self.here[name] if name in self.here else self.outer.get(name) if self.outer else None

    def grow(self, name: str, more: _Value) -> None:
        if name in self.here or not self.outer or self.get(name) is None:
            self.here[name] = _either(self.here.get(name) or _PLAIN, more)
            self.grown.add(name)
        else:
            self.outer.grow(name, more)

    def set(self, name: str, value: _Value) -> None:
        if name in self.shared and self.outer:
            self.outer.set(name, value)
        else:
            self.here[name] = value


_PLAIN = _Value()
_TOO_MANY = 12


class _TooLong(Exception):
    pass


class NeedsNewerPython(Exception):
    """The script may be written for a newer Python than the one the safety hook runs on."""


def _either(a: _Value, b: _Value, deep: int = 0) -> _Value:
    """A value that may be a or b."""
    if a == b or b is _PLAIN:
        return a
    if a is _PLAIN:
        return b
    if deep > 4:
        return _Value(shows=a.private() or b.private(), file=a.file or b.file)

    def both(x: _Value | None, y: _Value | None) -> _Value | None:
        return _either(x, y, deep + 1) if x and y else x or y

    parts = None
    if a.parts is not None or b.parts is not None:
        mine, theirs = dict(a.parts or ()), dict(b.parts or ())
        parts = tuple((k, both(mine.get(k), theirs.get(k)) or _PLAIN) for k in [*mine, *(k for k in theirs if k not in mine)][:60])
    one, items = both(a.one, b.one), None
    if a.items is not None and b.items is not None and len(a.items) == len(b.items):
        items = tuple(_either(x, y, deep + 1) for x, y in zip(a.items, b.items))
    else:
        for v in (*(a.items or ()), *(b.items or ())):
            one = both(one, v)
    return _Value(tuple(dict.fromkeys(a.texts + b.texts))[:_TOO_MANY], a.file or b.file, a.shows or b.shows, a.settings or b.settings,
                  a.given or b.given, a.screen or b.screen, one, both(a.keys, b.keys), parts, items,
                  tuple(dict.fromkeys(a.lists + b.lists))[:_TOO_MANY], a.by_code and b.by_code, a.does or b.does, a.thing or b.thing)


def _any_of(values: Iterable[_Value]) -> _Value:
    out = _PLAIN
    for v in values:
        out = _either(out, v)
    return out


def _each(v: _Value) -> _Value:
    """One of the things in it."""
    if v.keys is not None:
        return v.keys
    if v.one is not None:
        return _either(v.one, _any_of(v.items or ()))
    if v.items is not None:
        return _any_of(v.items)
    if v.lists:
        return replace(v, texts=tuple(f"{folder}/{pattern or '*'}" for folder, pattern, _ in v.lists))
    if v.settings and not v.shows:
        return _PLAIN                    # the settings' names
    return _Value(file=v.file, shows=v.private(), settings=v.settings)


def _many(one: _Value) -> _Value:
    return _Value(one=one)


def _name(e: ast.AST | None) -> str:
    return e.attr if isinstance(e, ast.Attribute) else e.id if isinstance(e, ast.Name) else ""


def _text(e: ast.AST | None) -> str | None:
    return e.value if isinstance(e, ast.Constant) and isinstance(e.value, str) else None


class _Script:
    def __init__(self, path: str, is_local_only: Callable[[str], bool], lists_local_only: Callable[[str, str, bool], bool],
                 refused: Callable[[str], bool], given: list[str]) -> None:
        self.path, self.given, self.refused = path, given, refused
        self.is_local_only, self.lists_local_only = is_local_only, lists_local_only
        self.looked: dict[tuple[str, str, bool], bool] = {}
        self.line: int | None = None                 # the first line that shows one
        self.steps = 0
        self.inside: list[object] = []               # the functions being gone through
        self.done: dict[tuple, tuple[_Value, dict[int, _Value]]] = {}
        self.grown: dict[int, _Value] = {}           # what the last function gone through added to what it was given
        self.reached: set[object] = set()
        self.commands: set[object] = set()           # functions with a decorator
        self.returns: list[list[_Value]] = []
        self.yields: list[list[_Value]] = []
        self.real: dict[str, str] = {}               # from x import y as z
        self.modules: set[str] = set()
        self.options: dict[str, _Value] = {}         # add_argument('--name', default=…)
        self.places: list[str] = []                  # add_argument('name')

    # --- paths ---

    def _path(self, *texts: str, file: bool = False) -> _Value:
        texts = tuple(dict.fromkeys(t for t in texts if len(t) < 300 and "\n" not in t))[:_TOO_MANY]
        return _Value(texts, file or any(self.is_local_only(t) for t in texts))

    def _joined(self, parts: list[_Value], between: str) -> _Value:
        """Pieces of a path or a text put together."""
        if not parts:
            return _PLAIN
        texts = list(parts[0].texts[:4]) or ["*"]
        for p in parts[1:]:
            texts = [f"{a}{between}{b}" for a in texts for b in p.texts[:4] or ("*",)][:_TOO_MANY]
        last = parts[-1]
        spelled = bool(last.texts) and not any("*" in t for t in last.texts)
        out = self._path(*texts, file=last.file or not spelled and any(p.file for p in parts))
        return replace(out, shows=any(p.private() for p in parts), lists=last.lists)

    def _found(self, lists: tuple[tuple[str, str, bool], ...], inherited: bool = False) -> _Value:
        """What going through these folders finds."""
        for one in lists:
            if one not in self.looked:
                self.looked[one] = not one[0].startswith("*") and self.lists_local_only(*one)   # a folder it can't know isn't searched
        return _Value(file=inherited or any(self.looked[one] for one in lists), lists=lists)

    def _list(self, called: str, folder: _Value, pattern: _Value) -> _Value:
        found = tuple((root, p, called in ("rglob", "walk") or "**" in p) for root in folder.texts or ("*",)
                      for p in pattern.texts or ("",))[:_TOO_MANY]
        out = self._found(found, any(self.is_local_only(f"{root}/x") for root, _, _ in found))
        if called == "walk":
            root = _Value(tuple(f for f in folder.texts))
            return _many(_Value(items=(root, _PLAIN, out)))
        return out

    def _keeps(self, test: ast.expr, yes: bool) -> dict[str, list[str]]:
        """{name: the patterns it's limited to} when this test comes out `yes`: p.suffix == '.md',
        name.endswith(('.md', '.txt')), p.name == 'RUBRIC.md'."""
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            return self._keeps(test.operand, not yes)
        if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And if yes else ast.Or):
            return {k: v for t in test.values for k, v in self._keeps(t, yes).items()}
        of: ast.AST | None = None
        ends: list[ast.expr] = []
        before = "*"
        if isinstance(test, ast.Compare) and isinstance(test.ops[0], (ast.Eq, ast.In) if yes else (ast.NotEq, ast.NotIn)):
            left, right = test.left, test.comparators[0]
            if isinstance(left, ast.Call) and _name(left.func) == "lower" and isinstance(left.func, ast.Attribute):
                left = left.func.value
            if isinstance(left, ast.Attribute) and left.attr in ("suffix", "name"):
                of, before = left.value, "*" if left.attr == "suffix" else ""
                ends = right.elts if isinstance(right, (ast.Tuple, ast.List, ast.Set)) else [right]
        elif yes and isinstance(test, ast.Call) and _name(test.func) == "endswith" and test.args and isinstance(test.func, ast.Attribute):
            of = test.func.value.value if _name(test.func.value) == "name" and isinstance(test.func.value, ast.Attribute) else test.func.value
            ends = test.args[0].elts if isinstance(test.args[0], ast.Tuple) else [test.args[0]]
        named = [_text(e) for e in ends]
        return {of.id: [before + n for n in named if n]} if isinstance(of, ast.Name) and named and all(named) else {}

    def _narrow(self, test: ast.expr, yes: bool, names: _Names) -> None:
        for name, patterns in self._keeps(test, yes).items():
            v = names.get(name)
            if v and v.lists:
                lists = tuple((root, p, every) for root, was, every in v.lists if was in ("", "*", "**/*", "**") for p in patterns)
                if lists:
                    names.set(name, replace(v, file=self._found(lists, any(
                        self.is_local_only(f"{root}/x") for root, _, _ in lists)).file, lists=lists, texts=()))

    # --- statements ---

    def _shown(self, node: ast.AST) -> None:
        if self.line is None:
            self.line = getattr(node, "lineno", 1)

    def go(self, body: list[ast.stmt], names: _Names) -> None:
        for s in body:
            self.steps += 1
            self._do(s, names)

    def _do(self, s: Any, names: _Names) -> None:
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            thing = _Thing(s, names)
            if s.decorator_list:
                self.commands.add(s)
            if isinstance(s, ast.ClassDef):
                thing.prints_fields = any("dataclass" in ast.dump(d) for d in s.decorator_list) or any(
                    _name(b) in ("NamedTuple", "BaseModel") for b in s.bases)
            names.set(s.name, _Value(thing=thing))
        elif isinstance(s, ast.Assign):
            value = self.see(s.value, names)
            for t in s.targets:
                self._put(t, value, names)
        elif isinstance(s, (ast.AnnAssign, ast.AugAssign)):
            if s.value is not None:
                value = self.see(s.value, names)
                if isinstance(s, ast.AugAssign):
                    was = self.see(s.target, names)
                    value = self._joined([was, value], "") if was.texts and not value.private() else _either(was, value)
                self._put(s.target, value, names)
        elif isinstance(s, (ast.For, ast.AsyncFor)):
            through = self.see(s.iter, names)
            for _ in range(2):
                self._put(s.target, self._pass_on(s.iter, self._own(through, "__iter__", names) or through, s.body), names)
                self._branch([s.body, []], names)
            self.go(s.orelse, names)
        elif isinstance(s, ast.While):
            for _ in range(2):
                self.see(s.test, names)
                self._branch([s.body, []], names)
            self.go(s.orelse, names)
        elif isinstance(s, ast.If):
            self.see(s.test, names)
            self._branch([s.body, s.orelse], names, [(s.test, True), (s.test, False)])
        elif isinstance(s, (ast.With, ast.AsyncWith)):
            for w in s.items:
                value = self.see(w.context_expr, names)
                if entered := self._own(value, "__enter__", names):
                    value = entered
                elif isinstance(w.context_expr, ast.Call) and (made := names.get(_name(w.context_expr.func))) and made.thing:
                    value = _each(value)        # @contextmanager: what it yields
                if w.optional_vars:
                    self._put(w.optional_vars, value, names)
            self.go(s.body, names)
        elif isinstance(s, ast.Try) or type(s).__name__ == "TryStar":
            self.go(s.body, names)
            self._branch([h.body for h in s.handlers] + [s.orelse], names)
            self.go(s.finalbody, names)
        elif type(s).__name__ == "Match":
            subject = self.see(s.subject, names)
            for c in s.cases:
                self._match(c.pattern, subject, names)
            self._branch([c.body for c in s.cases] + [[]], names)
        elif isinstance(s, ast.Return):
            value = self.see(s.value, names) if s.value else _PLAIN
            if self.returns:
                self.returns[-1].append(value)
        elif isinstance(s, ast.Raise):
            if s.exc and self.see(s.exc, names).private():
                self._shown(s)
        elif isinstance(s, ast.Assert):
            self.see(s.test, names)
            if s.msg and self.see(s.msg, names).private():
                self._shown(s)
        elif isinstance(s, (ast.Global, ast.Nonlocal)):
            names.shared.update(s.names)
        elif isinstance(s, (ast.Import, ast.ImportFrom)):
            for a in s.names:
                if isinstance(s, ast.ImportFrom):
                    self.real[a.asname or a.name] = a.name
                else:
                    self.modules.add((a.asname or a.name).split(".")[0])
        elif isinstance(s, ast.Expr):
            self.see(s.value, names)

    def _match(self, pattern: Any, subject: _Value, names: _Names) -> None:
        """The names a `case` fills."""
        if type(pattern).__name__ == "MatchSequence":
            for p in pattern.patterns:
                self._match(p, _each(subject), names)
        elif type(pattern).__name__ == "MatchMapping":
            for k, p in zip(pattern.keys, pattern.patterns):
                self._match(p, self._column(subject, [_text(k)], _PLAIN), names)
            if pattern.rest:
                names.set(pattern.rest, subject)
        else:
            for child in ast.iter_child_nodes(pattern):
                self._match(child, subject, names)
            if type(pattern).__name__ in ("MatchAs", "MatchStar") and pattern.name:
                names.set(pattern.name, subject)

    def _own(self, of: _Value, method: str, names: _Names) -> _Value | None:
        """What the script's own object gives for `with`, `for` or print."""
        mine = self._method(of, method, names)
        return self._call(mine.thing, [], {}, []) if mine and mine.thing else None

    def _branch(self, bodies: list[list[ast.stmt]], names: _Names, narrow: list[tuple[ast.expr, bool]] | None = None) -> None:
        """Each of these may be what runs: afterwards a name may hold what any of them left in it."""
        before, after = dict(names.here), []
        for i, body in enumerate(bodies):
            names.here = dict(before)
            if narrow:
                self._narrow(*narrow[i], names)
            self.go(body, names)
            if not (body and isinstance(body[-1], (ast.Continue, ast.Return, ast.Raise, ast.Break))) or len(bodies) == 1:
                after.append(names.here)
        names.here = before
        for left in after:
            if left is after[0]:
                names.here = dict(left)
                continue
            for k, v in left.items():
                names.here[k] = _either(names.here[k], v) if k in names.here else v

    def _pass_on(self, e: ast.expr, through: _Value, body: list[ast.stmt] | list[ast.expr]) -> _Value:
        """One thing of what a loop goes through. Settings that are picked by a test first, such as the
        course IDs, aren't the token."""
        if isinstance(e, ast.Call) and _name(e.func) == "items" and isinstance(e.func, ast.Attribute) and through.settings and body and (
                isinstance(body[0], (ast.If, ast.expr))):
            return _PLAIN
        return _each(through)

    def _put(self, target: ast.AST, value: _Value, names: _Names) -> None:
        if isinstance(target, ast.Name):
            names.set(target.id, value)
        elif isinstance(target, ast.Starred):
            self._put(target.value, _many(_each(value)), names)
        elif isinstance(target, (ast.Tuple, ast.List)):
            exact = value.items if value.items is not None and len(value.items) == len(target.elts) else None
            for i, t in enumerate(target.elts):
                self._put(t, exact[i] if exact else _each(value), names)
        elif isinstance(target, ast.Attribute):
            of = self.see(target.value, names)
            if of.thing and of.thing.code is None:
                was = of.thing.fields.get(target.attr)
                of.thing.fields[target.attr] = value if was is None else _either(was, value)
            elif isinstance(target.value, ast.Name) and not of.thing:
                # `session.headers = …` is kept apart: printing `session` or using it shows nothing
                names.set(f"{target.value.id}.{target.attr}", value)
        elif isinstance(target, ast.Subscript):
            key = self.see(target.slice, names)
            if (column := _text(target.slice)) is not None:
                self._grow(target.value, _Value(parts=((column, value),)), names)
            else:
                self._grow(target.value, _Value(one=value, keys=replace(key, texts=())), names)

    def _grow(self, of: ast.expr, more: _Value, names: _Names) -> None:
        """Something is added to what this name holds."""
        if isinstance(of, ast.Name):
            names.grow(of.id, more)
        elif isinstance(of, ast.Attribute):
            self._put(of, _either(self.see(of, names), more), names)
        elif isinstance(of, ast.Subscript):
            self._grow(of.value, _Value(one=more, keys=replace(self.see(of.slice, names), texts=())), names)
        elif isinstance(of, ast.Call) and isinstance(of.func, ast.Attribute) and of.func.attr in ("setdefault", "get") and of.args:
            # d.setdefault(section, []).append(name)
            self._grow(of.func.value, _Value(one=more, keys=replace(self.see(of.args[0], names), texts=())), names)

    # --- values ---

    def see(self, e: ast.AST | None, names: _Names) -> _Value:
        self.steps += 1
        if self.steps > _MOST_STEPS:
            raise _TooLong
        if e is None:
            return _PLAIN
        look = getattr(self, f"_see_{type(e).__name__}", None)
        if look:
            return look(e, names)
        for child in ast.iter_child_nodes(e):
            self.see(child, names)
        return _PLAIN

    def _see_Constant(self, e: ast.Constant, names: _Names) -> _Value:
        return self._path(e.value) if isinstance(e.value, str) else _PLAIN

    def _see_Name(self, e: ast.Name, names: _Names) -> _Value:
        v = names.get(e.id)
        if v is None:
            real = self.real.get(e.id, e.id)
            if real == "__file__":
                return _Value((self.path,))
            return self._well_known(real)
        if v.shows and v.one is None and v.parts is None and _IS_A_CODE.search(e.id):
            return replace(v, shows=False)
        return v

    def _well_known(self, name: str) -> _Value:
        if name == "environ":
            return _Value(shows=True, settings=True, keys=_PLAIN)
        if name in ("stdout", "stderr"):
            return _Value(screen=True)
        if name == "argv":
            words = ("", *self.given)
            return replace(self._path(*words), given=True, items=tuple(self._path(w) for w in words))
        if name in _SHOWS or name in _READS or name in _SAYS_LITTLE:
            return _Value(does=name)
        if name == "stdin" and self._path(*self.given).file:
            return _Value(shows=True, one=_Value(shows=True))
        return _PLAIN

    def _see_JoinedStr(self, e: ast.JoinedStr, names: _Names) -> _Value:
        return self._joined([self.see(v.value if isinstance(v, ast.FormattedValue) else v, names) for v in e.values], "")

    def _see_BinOp(self, e: ast.BinOp, names: _Names) -> _Value:
        left, right = self.see(e.left, names), self.see(e.right, names)
        if isinstance(e.op, ast.Div):
            return self._joined([left, right], "/")
        if isinstance(e.op, ast.Add) and (left.texts or right.texts):
            return self._joined([left, right], "")
        if isinstance(e.op, (ast.Add, ast.BitOr)):
            return _either(left, right)
        if isinstance(e.op, ast.Mod):
            return _Value(shows=left.private() or right.private())
        return left if isinstance(e.op, (ast.Sub, ast.Mult)) else _PLAIN

    def _see_BoolOp(self, e: ast.BoolOp, names: _Names) -> _Value:
        return _any_of([self.see(v, names) for v in e.values])

    def _see_IfExp(self, e: ast.IfExp, names: _Names) -> _Value:
        self.see(e.test, names)
        return _either(self.see(e.body, names), self.see(e.orelse, names))

    def _see_NamedExpr(self, e: ast.NamedExpr, names: _Names) -> _Value:
        value = self.see(e.value, names)
        self._put(e.target, value, names)
        return value

    def _see_Starred(self, e: ast.Starred, names: _Names) -> _Value:
        return _each(self.see(e.value, names))

    def _see_Await(self, e: ast.Await, names: _Names) -> _Value:
        return self.see(e.value, names)

    def _see_Lambda(self, e: ast.Lambda, names: _Names) -> _Value:
        return _Value(thing=_Thing(e, names))

    def _see_Tuple(self, e: ast.Tuple | ast.List | ast.Set, names: _Names) -> _Value:
        values = [self.see(v, names) for v in e.elts]
        if len(values) > 60 or any(isinstance(v, ast.Starred) for v in e.elts):
            return _many(_any_of(values))
        return _Value(items=tuple(values)) if values else _PLAIN

    _see_List = _see_Set = _see_Tuple

    def _see_Dict(self, e: ast.Dict, names: _Names) -> _Value:
        out = _PLAIN
        for k, v in zip(e.keys, e.values):
            value = self.see(v, names)
            if k is None:
                out = _either(out, replace(value, settings=False) if value.settings else value)
            elif (column := _text(k)) is not None:
                out = _either(out, _Value(parts=((column, value),))) if len(out.parts or ()) < 60 else out
            else:
                out = _either(out, _Value(one=value, keys=replace(self.see(k, names), texts=())))
        return out

    def _see_Yield(self, e: ast.Yield, names: _Names) -> _Value:
        value = self.see(e.value, names)
        if self.yields:
            self.yields[-1].append(value)
        return _PLAIN

    def _see_YieldFrom(self, e: ast.YieldFrom, names: _Names) -> _Value:
        value = _each(self.see(e.value, names))
        if self.yields:
            self.yields[-1].append(value)
        return _PLAIN

    def _comprehend(self, e: ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp, names: _Names) -> _Names:
        inner = _Names(names)
        for g in e.generators:
            through = self.see(g.iter, inner)
            self._put(g.target, self._pass_on(g.iter, self._own(through, "__iter__", inner) or through, g.ifs), inner)
            for test in g.ifs:
                self.see(test, inner)
                self._narrow(test, True, inner)
        return inner

    def _see_ListComp(self, e: ast.ListComp | ast.SetComp | ast.GeneratorExp, names: _Names) -> _Value:
        return _many(self.see(e.elt, self._comprehend(e, names)))

    _see_SetComp = _see_GeneratorExp = _see_ListComp

    def _see_DictComp(self, e: ast.DictComp, names: _Names) -> _Value:
        inner = self._comprehend(e, names)
        return _Value(one=self.see(e.value, inner), keys=replace(self.see(e.key, inner), texts=()))

    def _option(self, name: str) -> _Value:
        """args.master: what the command gives it, or its default."""
        said = [value for word, after in zip(self.given, [*self.given[1:], ""])
                for value in [word.partition("=")[2] if "=" in word else after]
                if word.startswith("-") and word.partition("=")[0].strip("-").replace("-", "_") == name]
        if said:
            return self._path(*said)
        if name in self.options:
            return self.options[name]
        return self._path(*(w for w in self.given if not w.startswith("-")))

    def _see_Attribute(self, e: ast.Attribute, names: _Names) -> _Value:
        if isinstance(e.value, ast.Name):
            if (kept := names.get(f"{e.value.id}.{e.attr}")) is not None:
                return kept
            if e.value.id in self.modules and names.get(e.value.id) is None:
                return self._well_known(e.attr)
            if e.value.id in self.real and names.get(e.value.id) is None and e.attr in _READS:
                return _Value(does=e.attr)          # Path.read_text, handed to map
        of = self.see(e.value, names)
        if of.thing and of.thing.code is None:
            if e.attr in of.thing.fields:
                return of.thing.fields[e.attr]
            return self._own(of, e.attr, names) or _PLAIN       # a property
        if of.given and of.items is None:
            return self._option(e.attr)
        if e.attr == "parent":
            return self._path(*(t.rpartition("/")[0] or "." for t in of.texts))
        if of.parts and e.attr in dict(of.parts):
            return dict(of.parts)[e.attr]
        if e.attr == "parents":
            return replace(_PLAIN, items=tuple(self._path(*(t.rsplit("/", n)[0] if t.count("/") >= n else "." for t in of.texts))
                                               for n in range(1, 6)))
        if of.screen or e.attr in _READS and (of.file or of.private()):
            return replace(of, does=e.attr)
        row_name = e.attr == "name" and of.shows and of.one is None     # a row's column, not a file's name
        if e.attr in _FACTS and not row_name or _IS_A_CODE.search(e.attr):
            return _PLAIN
        return replace(of, texts=()) if of.private() else _PLAIN

    def _see_Subscript(self, e: ast.Subscript, names: _Names) -> _Value:
        of, key = self.see(e.value, names), self.see(e.slice, names)
        if isinstance(e.slice, ast.Slice):
            return of if not of.texts else replace(of, texts=())
        if isinstance(e.slice, ast.Constant) and isinstance(e.slice.value, int) and of.items is not None:
            i = e.slice.value
            return of.items[i] if -len(of.items) <= i < len(of.items) else _PLAIN
        columns = [e.slice]
        if isinstance(e.slice, ast.Tuple) and e.slice.elts:    # d.loc[rows, ['code', 'score']]
            columns = [e.slice.elts[-1]]
        if isinstance(columns[0], (ast.List, ast.Tuple)):
            columns = columns[0].elts
        return self._column(of, [_text(c) for c in columns], key)

    def _column(self, of: _Value, columns: list[str | None], key: _Value) -> _Value:
        """row['deid_code'], by_code[code], settings['CANVAS_BASE_URL']"""
        named = bool(columns) and all(c is not None for c in columns)
        if of.parts is not None and named:
            known = dict(of.parts)
            found = [known[c] for c in columns if c in known]
            if found and len(found) == len(columns):
                return _any_of(found)
            if not of.shows and of.one is None:
                return _PLAIN
        if of.one is not None and not (of.one.settings and named):
            return _either(of.one, _any_of(of.items or ()))
        if of.parts is not None and not named:
            return _any_of([v for _, v in of.parts] + [_Value(shows=of.shows)])
        if of.settings or of.one is not None:
            return _Value(shows=any(c is not None and bool(_A_SECRET.search(c)) for c in columns))
        if named and not any(_IDENTIFIES.search(c or "") for c in columns):
            return _PLAIN
        return _Value(shows=of.private(), file=of.file and bool(of.lists))

    # --- calls ---

    def _see_Call(self, e: ast.Call, names: _Names) -> _Value:
        method = isinstance(e.func, ast.Attribute)
        called = e.func.attr if isinstance(e.func, ast.Attribute) else self.real.get(_name(e.func), _name(e.func))
        module = isinstance(e.func, ast.Attribute) and isinstance(e.func.value, ast.Name) and (
            e.func.value.id in self.modules or e.func.value.id in self.real) and names.get(e.func.value.id) is None
        of = self.see(e.func.value, names) if isinstance(e.func, ast.Attribute) and not module else None
        args = [self.see(a, names) for a in e.args]
        named = {k.arg: self.see(k.value, names) for k in e.keywords if k.arg}
        spread = [self.see(k.value, names) for k in e.keywords if k.arg is None]
        every = [*args, *named.values(), *spread]

        mine = names.get(e.func.id) if isinstance(e.func, ast.Name) else self._method(of, called, names) if of else None
        if of and of.given and of.items is None and called in self.options and self.options[called].thing:
            mine = self.options[called]             # set_defaults(func=show), then args.func(args)
        if mine and mine.does:
            called, of = mine.does, mine if mine.screen or mine.file else None
        if mine and mine.thing and mine.thing.code is not None:
            self.grown = {}
            out = self._call(mine.thing, args, named, spread)
            grown, self.grown = self.grown, {}
            for i, more in grown.items():
                if i < len(e.args):
                    self._grow(e.args[i], more, names)
            return out
        if called in _RUNS and e.args:
            self._runs(e, names)
        self._check_shown(e, called, of, args, named)
        if called in ("partial", "apply_async") and args and args[0].thing:
            return self._call(args[0].thing, args[1:], named, spread)
        if called in _USES and args and (args[0].thing or args[0].does):
            return self._used(called, of, args, e)
        if called in _WAITS and args and not (isinstance(e.func, ast.Attribute) and _name(e.func.value) == "subprocess"):
            return args[0]
        if called in ("to_csv", "to_json", "to_string", "to_markdown", "dump") and e.args and any(
                v.private() for v in (of, *args) if v) and isinstance(e.args[-1], ast.Name) and not args[-1].texts:
            self._grow(e.args[-1], _Value(shows=True), names)       # written to a text in memory
        if called == "set_defaults":
            self.options.update(named)
        if called == "namedtuple":
            return _Value(does="tuple")
        if called in ("findall", "finditer") and e.args and (pattern := _text(e.args[0])) is not None:
            captured = re.findall(r"(?<!\\)\((?!\?)([^()]*)\)", pattern) or [pattern]
            if all(_ONLY_NUMBERS.fullmatch(c) for c in captured):
                return _PLAIN
        if called == "add_argument":
            self._adds_option(e, named)
        if called in ("parse_args", "parse_known_args", "parse"):
            given = replace(self._path(*self.given), given=True)
            return _Value(items=(given, _PLAIN)) if called == "parse_known_args" else given
        if called in ("vars",) and args:
            return args[0]
        if called in _ADDS and isinstance(e.func, ast.Attribute) and not module and not (of and of.screen):
            if called == "setdefault" and args:
                self._grow(e.func.value, _Value(one=args[-1] if len(args) > 1 else _PLAIN, keys=replace(args[0], texts=())), names)
                return of or _PLAIN
            for v in args if called != "insert" else args[1:]:
                self._grow(e.func.value, v if called in ("update", "extend", "write", "add_column") else _many(_any_of(args) if called == "add_row" else v), names)
            return of or _PLAIN
        if called in _LISTS:
            if module or of is None:
                whole = args[0] if args else self._path(".")
                if called in ("glob", "iglob"):
                    return self._globbed(whole)
                return self._list(called, whole, _PLAIN)
            return self._list(called, of, args[0] if args else _PLAIN)
        path = self._about_path(called, of, args, method)
        if path is not None:
            return path
        if called in _READS:
            return self._read(called, of, every)
        if called in ("getenv", "get", "pop") and e.args and (called == "getenv" or of is not None):
            base = self._well_known("environ") if called == "getenv" else of or _PLAIN
            if base.given:
                return self._option(_text(e.args[0]) or "")
            return _either(self._column(base, [_text(e.args[0])], args[0]), args[1] if len(args) > 1 else _PLAIN)
        if called in _SAYS_LITTLE:
            return _PLAIN
        return self._hands_on(called, of, args, every, e)

    def _used(self, called: str, of: _Value | None, args: list[_Value], e: ast.Call) -> _Value:
        """map(print, rows), rows.apply(show), asyncio.to_thread(path.read_text)"""
        what, rest = args[0], args[1:]
        one_by_one = called not in ("to_thread", "submit", "run_in_executor")
        if one_by_one:
            rest = [_each(a) for a in rest or ([of] if of is not None else [])]
        if called == "filter":
            return args[1] if len(args) > 1 else _PLAIN
        if what.thing:
            out = self._call(what.thing, rest, {}, [])
        else:
            self._check_shown(e, what.does, what if what.screen else None, rest, {})
            out = self._read(what.does, what, rest) if what.does in _READS else _PLAIN
        return _many(out) if one_by_one else out

    def _hands_on(self, called: str, of: _Value | None, args: list[_Value], every: list[_Value], e: ast.Call) -> _Value:
        if called == "keys" and of is not None:
            return _many(of.keys) if of.keys else _PLAIN
        if called == "items" and of is not None:
            if of.settings:
                return _Value(one=_Value(items=(_PLAIN, _Value(shows=True))), settings=True)
            value = of.one or (_any_of(v for _, v in of.parts) if of.parts else _Value(shows=of.private()))
            return _many(_Value(items=(of.keys or _Value(shows=of.shows), value)))
        if called == "iterrows" and of is not None:
            return _many(_Value(items=(_PLAIN, _Value(shows=of.private()))))
        if called == "enumerate" and args:
            return _many(_Value(items=(_PLAIN, _each(args[0]))))
        if called == "zip" and args:
            return _many(_Value(items=tuple(_each(a) for a in args)))
        if called == "groupby" and args and (of is None or not of.private()):
            return _many(_Value(items=(_PLAIN, _many(_each(args[0])))))
        if called in ("join", "list", "sorted", "set", "tuple", "iter", "reversed") and args and args[0].keys is not None:
            return _many(args[0].keys)              # a dictionary gives its keys
        if called == "next" and args:
            return _either(_each(args[0]), args[1] if len(args) > 1 else _PLAIN)
        if called in ("max", "min", "choice") and args:
            return _each(args[0]) if len(args) == 1 else _any_of(args)
        if called == "drop" and of is not None and "columns" in {k.arg for k in e.keywords} and any(
                _IDENTIFIES.search(t) for a in every for v in (a, *(a.items or ())) for t in v.texts):
            return _PLAIN
        if called in _KEEPS_ROWS:
            source = of if of is not None and called in ("copy", "values") else args[-1] if args and called == "filter" else args[0] if args else of
            source = source or _PLAIN
            return replace(source, settings=False) if called != "values" or source.one is None else _many(source.one)
        if called in ("writer", "DictWriter", "Console", "StreamHandler") and any(a.screen for a in every):
            return _Value(screen=True)
        shows = called in _HANDS_ON and any(a.private() for a in every) or of is not None and of.private()
        if called == "dict" and not shows:
            return args[0] if args else _Value(parts=tuple((k.arg, _PLAIN) for k in e.keywords if k.arg))
        told = [a for a in (of, *every) if a is not None and a.private()]
        file = any(a.file for a in args) or of is not None and of.file
        return _Value(shows=shows, file=file and called not in _HANDS_ON, settings=shows and all(a.settings for a in told))

    def _method(self, of: _Value, called: str, names: _Names) -> _Value | None:
        """One of the script's own methods, looked for in its class and the classes that's made from."""
        if not of.thing:
            return None
        owner = of.thing.me.thing if of.thing.code is None and of.thing.me else of.thing
        seen = 0
        while owner and isinstance(owner.code, ast.ClassDef) and seen < 5:
            for s in owner.code.body:
                if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)) and s.name == called:
                    fixed = any(_name(d) == "staticmethod" for d in s.decorator_list)
                    return _Value(thing=_Thing(s, owner.names, me=None if fixed else of))
            parent = next((names.get(_name(b)) for b in owner.code.bases if names.get(_name(b))), None)
            owner, seen = parent.thing if parent else None, seen + 1
        return None

    def _call(self, thing: _Thing, args: list[_Value], named: dict[str, _Value], spread: list[_Value]) -> _Value:
        """Go through one of the script's own functions with these values."""
        code = thing.code
        if isinstance(code, ast.ClassDef):
            return self._make(thing, args, named, spread)
        if code is None or code in self.inside or len(self.inside) > 12:
            return _PLAIN
        self.reached.add(code)
        key = (code, tuple(args), tuple(sorted(named.items(), key=lambda kv: kv[0])), tuple(spread), thing.me)
        alone = thing.me is None
        if alone and key in self.done:
            out, self.grown = self.done[key]
            return out
        inner = _Names(thing.names)
        spec = code.args
        places = [a.arg for a in (*spec.posonlyargs, *spec.args)]
        defaults = dict(zip(reversed(places), reversed(spec.defaults)))
        defaults.update({a.arg: d for a, d in zip(spec.kwonlyargs, spec.kw_defaults) if d})
        for name, default in defaults.items():
            inner.here[name] = self.see(default, thing.names or inner)
        for name in [a for a in (*places, *(a.arg for a in spec.kwonlyargs)) if a not in defaults]:
            # one a command fills in (click) is what the command gives
            inner.here[name] = self._option(name) if code in self.commands else _any_of(spread)
        values = [thing.me, *args] if thing.me else args
        inner.here.update(zip(places, values))
        inner.here.update({k: v for k, v in named.items() if k in {*places, *(a.arg for a in spec.kwonlyargs)}})
        if spec.vararg:
            inner.here[spec.vararg.arg] = _Value(items=tuple(values[len(places):]))
        if spec.kwarg:
            inner.here[spec.kwarg.arg] = _either(_Value(parts=tuple(named.items())), _any_of(spread))
        self.inside.append(code)
        if isinstance(code, ast.Lambda):
            out = self.see(code.body, inner)
        else:
            self.returns.append([])
            self.yields.append([])
            self.go(code.body, inner)
            given, made = self.returns.pop(), self.yields.pop()
            out = _many(_any_of(made)) if made else _any_of(given)
        self.inside.pop()
        self.grown = {i - bool(thing.me): inner.here[p] for i, p in enumerate(places) if p in inner.grown}
        if alone:
            self.done[key] = out, self.grown
        return out

    def _make(self, kind: _Thing, args: list[_Value], named: dict[str, _Value], spread: list[_Value]) -> _Value:
        """An object of one of the script's own classes."""
        new = _Thing(None, kind.names, me=_Value(thing=kind), prints_fields=kind.prints_fields)
        out = _Value(thing=new)
        code = kind.code
        if isinstance(code, ast.ClassDef):
            fields = [s.target.id for s in code.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)]
            for s in code.body:
                if isinstance(s, (ast.Assign, ast.AnnAssign)) and s.value:
                    for t in s.targets if isinstance(s, ast.Assign) else [s.target]:
                        if isinstance(t, ast.Name):
                            new.fields[t.id] = self.see(s.value, kind.names or _Names())
            init = self._method(out, "__init__", kind.names or _Names())
            if init and init.thing:
                self._call(init.thing, args, named, spread)
            else:
                new.fields.update(zip(fields, args))
                new.fields.update(named)
                for name in fields if spread else ():
                    new.fields.setdefault(name, _Value(shows=any(s.private() for s in spread) and bool(_IDENTIFIES.search(name))))
        return out

    def _about_path(self, called: str, of: _Value | None, args: list[_Value], method: bool) -> _Value | None:
        """Functions that build a path."""
        if called in ("cwd", "getcwd"):
            return self._path(".")
        if called in ("Path", "PurePath"):
            return self._joined(args, "/") if args else self._path(".")
        if called == "joinpath" and of is not None:
            return self._joined([of, *args], "/")
        if called == "join" and (of is None or not of.texts) and args:
            return self._joined(args, "/")
        if called in ("resolve", "absolute", "expanduser", "as_posix", "relative_to") and of is not None:
            return of
        if called in ("abspath", "realpath", "expanduser", "normpath", "fspath", "str", "PurePosixPath") and args and (args[0].texts or args[0].file):
            return args[0]
        if called == "dirname" and args:
            return self._path(*(t.rpartition("/")[0] or "." for t in args[0].texts))
        if called == "with_name" and of is not None and args:
            return self._joined([self._path(*(t.rpartition("/")[0] or "." for t in of.texts)), args[0]], "/")
        if called in ("strip", "rstrip", "lower", "replace") and of is not None and of.texts and not of.private():
            return of
        return None

    def _globbed(self, whole: _Value) -> _Value:
        """glob.glob('grading/*/feedback/*.csv')"""
        lists = []
        for t in whole.texts or ():
            folder = t.split("*")[0].rpartition("/")[0]
            lists.append((folder or ".", t[len(folder):].lstrip("/") if folder else t, "**" in t))
        return replace(self._found(tuple(lists), whole.file), texts=whole.texts)

    def _read(self, called: str, of: _Value | None, every: list[_Value]) -> _Value:
        sources = [v for v in (of, *every) if v is not None]
        if called == "input":
            sources = [self._well_known("stdin")]
        private = [v for v in sources if v.file or v.private()]
        if not private:
            return _PLAIN
        settings = all(v.settings or v.texts and all(re.search(r"(?:^|/)\.env$", t) for t in v.texts) for v in private)
        by_code = all(v.by_code or v.texts and all(t.endswith(".keymap.json") for t in v.texts) for v in private)
        row = _Value(shows=True, settings=settings, by_code=by_code)
        if by_code and called in ("load", "loads"):
            return _Value(one=row, keys=_PLAIN)
        return _Value(shows=True, settings=settings, by_code=by_code, one=row) if called in _READS_ROWS else row

    def _adds_option(self, e: ast.Call, named: dict[str, _Value]) -> None:
        flags = [t for t in map(_text, e.args) if t]
        long = next((f for f in flags if f.startswith("--")), flags[0] if flags else "")
        name = (next((t for k in e.keywords if k.arg == "dest" and (t := _text(k.value))), None) or long.lstrip("-")).replace("-", "_")
        if long.startswith("-") or "default" in named:
            self.options[name] = named.get("default", _PLAIN)

    def _check_shown(self, e: ast.Call, called: str, of: _Value | None, args: list[_Value], named: dict[str, _Value]) -> None:
        to = named.get("file")
        private = any(a.private() or any((v := self._own(a, m, _Names())) and v.private() for m in ("__str__", "__repr__"))
                      for a in args)
        on_screen = any(a.screen for a in [*args, *named.values()])
        if called in _SHOWS and private and (to is None or to.screen):
            self._shown(e)
        elif (private or of is not None and of.private()) and (on_screen or of is not None and of.screen) and called not in (
                "writer", "DictWriter"):
            self._shown(e)

    def _runs(self, e: ast.Call, names: _Names) -> None:
        """subprocess.run(['cat', path]): read as the command it is."""
        first = self.see(e.args[0], names)
        words = first.items if first.items is not None else (first,)
        told = " ".join(next((t for t in w.texts if self.is_local_only(t)), w.texts[0] if w.texts else "x") for w in words)
        if self.refused(told):
            self._shown(e)

    def follow(self, tree: ast.Module) -> int | None:
        names = _Names()
        self.go(tree.body, names)
        # Functions nothing in the script calls by name: a command's own (click), or one handed to something else.
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n not in self.reached and self.line is None:
                self._call(_Thing(n, names), [], {}, [])
        return self.line


def line_that_shows(code: str, path: str, is_local_only: Callable[[str], bool],
                    lists_local_only: Callable[[str, str, bool], bool], refused: Callable[[str], bool],
                    given: list[str]) -> int | None:
    """The line of this script that would show a local-only file, or None. `given`: what the command
    hands the script. `refused`: a command the script runs would be refused on its own."""
    script = _Script(path, is_local_only, lists_local_only, refused, given)
    usual = sys.getrecursionlimit()
    try:
        sys.setrecursionlimit(max(usual, 8000))      # a long sum of texts is that many steps deep
        return script.follow(ast.parse(code))
    except (SyntaxError, ValueError) as unread:
        if isinstance(unread, SyntaxError) and sys.version_info < (3, 14):
            raise NeedsNewerPython from unread
        return None                          # Python couldn't run it either
    except (_TooLong, RecursionError):
        return script.line
    finally:
        sys.setrecursionlimit(usual)
