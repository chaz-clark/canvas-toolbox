"""scripts/check_all.py runs each test file once; --changed runs those a branch needs."""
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


def test_the_shares_of_a_long_file_run_every_test_once():
    whole, shared = check_all.shares(["short", "long", "new"], {"short": 2, "long": 35})
    assert whole == ["short", "new"] and shared == [("long", i, 4) for i in range(4)]
    ran = []
    for _, i, k in shared:
        tests = list(range(10))
        check_all.Share(i, k).pytest_collection_modifyitems(tests)
        ran += tests
    assert sorted(ran) == list(range(10))


def test_github_runs_all_of_it_on_every_pr():
    """--changed can miss a test, so the full run before a merge is never narrowed."""
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    job = text.split("smoke-and-unit:", 1)[1].split("credentials-cross-platform:", 1)[0]
    assert "        run: uv run python scripts/check_all.py\n" in job


FILES = {"lib/tests/test_a.py": "import grader_push\n", "lib/tests/test_b.py": "run('grader_push_comments.py')",
         "lib/tests/test_scan.py": "TOOLS.glob('*.py')", "lib/tests/test_slow_scan.py": "TOOLS.glob('*.py')",
         "lib/tests/test_skill.py": "'skills/grading/SKILL.md'", "lib/tests/test_c.py": "nothing"}


def _needed(*changes):
    got = check_all.needed(FILES, list(changes), {"lib/tests/test_slow_scan.py": 40})
    return {Path(f).stem.removeprefix("test_") for f in got} - {"scan"}  # a quick scan always runs


def test_changed_picks_the_tests_that_name_a_changed_file():
    assert "lib/tests/test_scan.py" in check_all.needed(FILES, [], {})
    assert _needed("lib/tools/grader_push.py") == {"a"}  # not grader_push_comments
    assert _needed("lib/tools/grader_push_comments.py") == {"b"}
    assert _needed("lib/tests/test_c.py", "CHANGELOG.md", "pyproject.toml") == {"c"}
    assert _needed("skills/grading/SKILL.md") == {"skill"}
    assert _needed("skills/audit/SKILL.md") == set()
    assert _needed("AGENTS.md") == set()
    surface = {"surface": "import outside_surface as o"}  # a new option has to be listed (#1177)
    assert check_all.needed(surface, ["lib/tools/grader_push.py"], {"surface": 40}) == ["surface"]
    assert check_all.needed(surface, ["docs/a.md"], {"surface": 40}) == []
    assert "own" in check_all.needed({"own": 'ROOT / "AGENTS.md"'}, ["AGENTS.md"], {})
    assert _needed("lib/tests/conftest.py") == {"a", "b", "c", "skill", "slow_scan"}
