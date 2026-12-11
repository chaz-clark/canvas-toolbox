"""sync_context.sh finds the course folder in both layouts.

In the nested layout (the default since 2.27, #690) the toolkit is a subfolder of the
course folder. The script looked for .env two levels above itself, inside the
toolkit, so it stopped with ".env not found" in every nested course folder.
"""
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"

pytestmark = pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"),
                                reason="bash script")


def _layout(root: Path, nested: bool) -> tuple[Path, Path]:
    course = root / "course-folder"
    toolkit = course / "canvas-toolbox" if nested else course
    (toolkit / "lib/tools").mkdir(parents=True)
    shutil.copy(TOOLS / "sync_context.sh", toolkit / "lib/tools/sync_context.sh")
    (toolkit / "lib/tools/canvas_sync.py").write_text("# stub\n")
    (course / ".env").write_text("MASTER_COURSE_ID=111\nS1_COURSE_ID=222\n")
    fake = root / "bin"
    fake.mkdir()
    uv = fake / "uv"
    uv.write_text('#!/bin/sh\necho "cwd=$(pwd)"\necho "course=$CANVAS_COURSE_ID"\necho "args=$*"\n')
    uv.chmod(uv.stat().st_mode | stat.S_IEXEC)
    return course, toolkit


@pytest.mark.parametrize("nested", [True, False])
def test_it_finds_the_course_folder_in_both_layouts(tmp_path, nested):
    course, toolkit = _layout(tmp_path, nested)
    out = subprocess.run(["bash", str(toolkit / "lib/tools/sync_context.sh"), "s1", "--status"],
                         capture_output=True, text=True, timeout=30,
                         env={**os.environ, "PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin"})
    assert out.returncode == 0, out.stderr
    assert f"cwd={(course / 's1').resolve()}" in out.stdout
    assert "course=222" in out.stdout
    assert f"--project {toolkit.resolve()} python {(toolkit / 'lib/tools/canvas_sync.py').resolve()} --status" \
        in out.stdout
