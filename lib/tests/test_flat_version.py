"""A flat course folder has its own pyproject.toml, so `--version` read the course's version
(0.1.0) as the toolkit's. The toolkit's own is in the hidden clone."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "__toolbox_version__.py"


def _version(root: Path) -> str:
    (root / "lib" / "tools").mkdir(parents=True)
    shutil.copy(TOOL, root / "lib" / "tools" / "v.py")
    code = ("import importlib.metadata as m\n"
            "def none(n): raise m.PackageNotFoundError(n)\n"
            "m.version = none\nimport v; print(v.__version__)")
    return subprocess.run([sys.executable, "-c", code], cwd=root / "lib" / "tools",
                          capture_output=True, text=True, check=True).stdout.strip()


@pytest.mark.parametrize("clone, want", [(True, "9.8.7"), (False, "0.0.0+unknown")])
def test_a_flat_folder_reports_the_toolkits_version_not_the_courses(tmp_path, clone, want):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "course"\nversion = "0.1.0"\n')
    if clone:
        (tmp_path / ".canvas-toolbox").mkdir()
        (tmp_path / ".canvas-toolbox" / "pyproject.toml").write_text(
            '[project]\nname = "canvas-toolbox"\nversion = "9.8.7"\n')
    assert _version(tmp_path) == want


def test_the_hidden_clone_wins_over_a_course_file_left_with_the_toolkits_name(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "canvas-toolbox"\nversion = "1.22.0"\n')
    (tmp_path / ".canvas-toolbox").mkdir()
    (tmp_path / ".canvas-toolbox" / "pyproject.toml").write_text(
        '[project]\nname = "canvas-toolbox"\nversion = "9.8.7"\n')
    assert _version(tmp_path) == "9.8.7"


def test_the_toolkit_reports_its_own(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "canvas-toolbox"\nversion = "9.9.9"\n')
    assert _version(tmp_path) == "9.9.9"
