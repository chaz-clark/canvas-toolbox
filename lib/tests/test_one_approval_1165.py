"""Tests: one change takes one approval (#1165). In Codex, a correction ran with --update,
was approved, stopped because --yes was missing, and was asked for again; turning automatic
mode off asked too; and a refused settings command didn't say how to write it."""
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import allow_learning as al  # noqa: E402
import grade_guardian as gg  # noqa: E402

RUN = "uv run python canvas-toolbox/lib/tools/"
# Tools that stop without --yes when nobody is at a terminal
NEEDS_YES = [p for p in sorted(TOOLS.glob("grader_*.py"))
             if "standing_push_decision(args.yes" in p.read_text(encoding="utf-8")] + [
    TOOLS / "grader_completion.py", TOOLS / "grader_push.py"]


@pytest.mark.parametrize("tool", NEEDS_YES, ids=lambda p: p.name)
def test_the_preview_names_the_whole_command(tool):
    code = tool.read_text(encoding="utf-8")
    assert "run it with --update --yes" in code
    assert not re.search(r"Add --update to", code)


@pytest.fixture
def rules(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".codex").mkdir()
    monkeypatch.setattr(al, "uses_codex", lambda root: True)
    assert al.ensure_codex_asks(tmp_path, apply=True) == "added"
    return tmp_path / al.CODEX_ASKS


def _lines(path, *words):
    return [ln for ln in path.read_text(encoding="utf-8").splitlines() if all(w in ln for w in words)]


def test_only_turning_automatic_mode_on_asks(rules):
    on = _lines(rules, "automatic_mode.py", '"--on"')
    off = _lines(rules, "automatic_mode.py", '"--off"')
    assert on and all('decision = "prompt"' in ln for ln in on)
    assert off and all('decision = "allow"' in ln and '"--on"' not in ln for ln in off)
    assert len(on) + len(off) == len(_lines(rules, "automatic_mode.py"))  # no rule for every run


@pytest.mark.skipif(not shutil.which("codex"), reason="Codex isn't installed here")
@pytest.mark.parametrize("args, decision", [("--off", "allow"), ("--status", "allow"), ("--on", "prompt")])
def test_codex_itself_decides_so(rules, args, decision):
    out = subprocess.run(["codex", "execpolicy", "check", "--rules", str(rules), "--",
                          *f"{RUN}automatic_mode.py {args}".split()], capture_output=True, text=True, timeout=30)
    assert f'"decision":"{decision}"' in out.stdout.replace(" ", ""), out.stdout + out.stderr


@pytest.mark.parametrize("cmd", [f"cd x && {RUN}toolkit_settings.py --set automatic-mode off",
                                 f"X=$(pwd) {RUN}automatic_mode.py --off | tail -1"])
def test_a_refused_settings_command_says_how_to_write_it(cmd):
    said = gg.evaluate("Bash", {"command": cmd})
    assert said and "toolkit_settings.py --set automatic-mode off" in said and "on its own line" in said
    named = re.search(r"`(uv run [^`]+)`", said).group(1).replace("<toolkit folder>", "canvas-toolbox")
    assert gg.evaluate("Bash", {"command": named}) is None  # what it names is let through


def test_the_grading_skill_never_shows_the_command_that_asks_twice():
    """An agent copies these: --update without --yes stops after the click."""
    skill = TOOLS.parent.parent / "skills" / "grading"
    tools = "|".join(p.stem for p in NEEDS_YES)
    for path in [skill / "SKILL.md", *sorted((skill / "references").glob("*.md"))]:
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(rf"(?:{tools})\.py[^|]*--(?:csv|assignment-id|roster-csv)", line) and "--update" in line:
                assert "--update --yes" in line, f"{path.name}: {line}"
