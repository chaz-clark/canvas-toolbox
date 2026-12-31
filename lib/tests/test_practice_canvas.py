"""scripts/practice_canvas.py is for a Canvas on this computer only."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_it_never_talks_to_a_real_canvas():
    source = (ROOT / "scripts" / "practice_canvas.py").read_text(encoding="utf-8")
    assert "http://localhost" in source and "https://" not in source and "CANVAS_BASE_URL\")" not in source


def test_it_explains_itself_without_a_canvas():
    r = subprocess.run([sys.executable, "scripts/practice_canvas.py", "--help"], cwd=ROOT,
                       capture_output=True, text=True)
    assert r.returncode == 0 and "--lose" in r.stdout
