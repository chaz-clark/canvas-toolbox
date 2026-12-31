"""scripts/check_all.py runs everything GitHub's `smoke-and-unit` runs, each test file once."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import check_all  # noqa: E402


def test_each_file_is_in_one_part_and_the_long_ones_are_apart():
    files = [f"f{i}" for i in range(9)]
    parts = check_all.split(files, {"f0": 60, "f1": 50}, 3)
    assert sorted(sum(parts, [])) == files
    assert not any({"f0", "f1"} <= set(p) for p in parts)


GITHUB_ONLY = {"Compile lib/tools/*.py + lib/agents/*.py", "--help smoke on every CLI tool",
               "actionlint (.github/workflows)"}  # named in check_all.py's docstring
SETUP = {"Set up uv (Python pinned via .python-version)", "Install dependencies (incl. dev group for pytest)"}


def test_a_check_github_runs_is_run_here_too():
    """A new check in the workflow is added to check_all.py, or to GITHUB_ONLY and its docstring."""
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    job = text.split("smoke-and-unit:", 1)[1].split("credentials-cross-platform:", 1)[0]
    here = {" ".join(a).removeprefix("-m ") for a in check_all.CHECKS.values()}
    there = {m.removeprefix("python ") for m in re.findall(r"run: uv run (.+)", job)}
    assert {t for t in there if not t.startswith("pytest")} == here
    steps = set(re.findall(r"- name: (.+)", job)) - GITHUB_ONLY - SETUP
    assert len(steps) == len(here) + 1, steps  # +1: the tests
    assert "pytest lib/tests/ -v --ignore-glob='*/test_sprint*.py'" in there
