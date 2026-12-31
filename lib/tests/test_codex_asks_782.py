"""Tests: in Codex, every tool that changes Canvas asks, even after "always approve" (#782).

Codex hooks can't make Codex ask, but a project rule can: the strictest matching
rule wins, so a "prompt" rule beats the "always approve" Codex saves for every
folder. The update writes those rules from grade_guardian's tables.
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import allow_learning as al  # noqa: E402
import grade_guardian as gg  # noqa: E402

WRITERS = set(gg.CANVAS_WRITERS) | set(gg.OUTSIDE_WRITERS) | {"grader_push.py", "automatic_mode.py"}


def _patterns(text):
    return [json.loads(m) for m in re.findall(r"pattern = (\[.*?\]), decision", text)]


def test_the_writers_are_the_safety_hooks_own_tables():
    assert al.codex_writers() == WRITERS


def test_every_writer_asks_in_every_layout_and_nothing_else_does():
    text = al.codex_ask_rules(WRITERS)
    assert text.count('decision = "prompt"') == len(_patterns(text))
    named = set()
    for pat in _patterns(text):
        for tok in pat[-1]:
            named.add(re.split(r"[/\\]", tok)[-1])
    assert named == WRITERS
    tokens = {t for pat in _patterns(text) for t in pat[-1]}
    for w in WRITERS:
        assert f"lib/tools/{w}" in tokens and f"canvas-toolbox/lib/tools/{w}" in tokens


def _course(tmp_path, monkeypatch, codex=True):
    monkeypatch.setattr(al.Path, "home", classmethod(lambda cls: tmp_path / "home"))
    root = tmp_path / "course"
    root.mkdir()
    if codex:
        (root / ".codex").mkdir()
    return root


def test_the_update_writes_the_rules_once_and_rewrites_an_edit(tmp_path, monkeypatch):
    root = _course(tmp_path, monkeypatch)
    assert al.ensure_codex_asks(root, apply=False) == "would be added"
    assert not (root / al.CODEX_ASKS).exists()
    assert al.ensure_codex_asks(root, apply=True) == "added"
    assert (root / al.CODEX_ASKS).read_text().startswith(
        al.codex_ask_rules(WRITERS - {"automatic_mode.py"}))  # its --on has a rule of its own (#1165)
    assert al.ensure_codex_asks(root, apply=True) == "present"
    (root / al.CODEX_ASKS).write_text("edited\n")
    assert al.ensure_codex_asks(root, apply=True) == "updated"
    assert "lib/tools/canvas_sync.py" in (root / al.CODEX_ASKS).read_text()


def test_the_remember_rules_file_is_left_alone(tmp_path, monkeypatch):
    root = _course(tmp_path, monkeypatch)
    (root / al.CODEX_RULES).parent.mkdir(parents=True)
    (root / al.CODEX_RULES).write_text("allow line\n")
    al.ensure_codex_asks(root, apply=True)
    assert (root / al.CODEX_RULES).read_text() == "allow line\n"


def test_nothing_is_written_where_codex_isnt_used(tmp_path, monkeypatch):
    root = _course(tmp_path, monkeypatch, codex=False)
    assert al.ensure_codex_asks(root, apply=True) == "not used"
    assert al.describe_codex_asks("not used") == ""
    assert not (root / ".codex").exists()


def test_the_update_says_it_in_plain_words():
    line = al.describe_codex_asks("added")
    assert "Codex" in line and "Canvas" in line and "trusts this course folder" in line


def test_a_renamed_toolkit_folder_is_covered(tmp_path, monkeypatch):
    root = _course(tmp_path, monkeypatch)
    al.ensure_codex_asks(root, apply=True, toolkit_subdir="toolbox")
    text = (root / al.CODEX_ASKS).read_text()
    assert "toolbox/lib/tools/canvas_sync.py" in text and '"--project=toolbox"' in text


RUN_FORMS = [
    "uv run python lib/tools/canvas_sync.py --update",
    "uv run python ./lib/tools/canvas_sync.py --update",
    "uv run lib/tools/canvas_sync.py --update",
    "uv run --no-sync python lib/tools/canvas_sync.py --update",
    "uv run python canvas-toolbox/lib/tools/canvas_sync.py --update",
    "uv run --project canvas-toolbox python canvas-toolbox/lib/tools/canvas_sync.py --update",
    "uv run --project=toolbox python toolbox/lib/tools/canvas_sync.py --update",
    "python3 lib/tools/grader_push.py --update",
    "py -3 lib/tools/exempt_by_date.py --apply",
    "py lib\\tools\\canvas_sync.py --update",
    "uv run python canvas-toolbox\\lib\\tools\\canvas_sync.py --update",
]


@pytest.mark.skipif(not shutil.which("codex"), reason="Codex isn't installed here")
@pytest.mark.parametrize("cmd", RUN_FORMS)
def test_codex_itself_asks_despite_an_always_approve(tmp_path, cmd):
    asks = tmp_path / "asks.rules"
    asks.write_text(al.codex_ask_rules(WRITERS, "toolbox"))
    always = tmp_path / "default.rules"
    words = cmd.split()
    always.write_text(f"prefix_rule(pattern = {json.dumps(words[:-1])}, decision = \"allow\")\n")
    out = subprocess.run(["codex", "execpolicy", "check", "-r", str(always), "-r", str(asks), *words],
                         capture_output=True, text=True, timeout=60)
    assert json.loads(out.stdout)["decision"] == "prompt"


@pytest.mark.skipif(not shutil.which("codex"), reason="Codex isn't installed here")
def test_codex_doesnt_ask_for_a_tool_that_never_changes_canvas(tmp_path):
    asks = tmp_path / "asks.rules"
    asks.write_text(al.codex_ask_rules(WRITERS))
    out = subprocess.run(["codex", "execpolicy", "check", "-r", str(asks),
                          "uv", "run", "python", "lib/tools/course_audit.py"],
                         capture_output=True, text=True, timeout=60)
    assert "prompt" not in out.stdout
