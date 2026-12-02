"""
Sprint 2 regression tests — Safe to Work In
Covers issues: #4, #6

Live: each reads the one sandbox pull a session makes (conftest.sandbox_pull),
which first plants the local-only files a pull must keep (conftest.PULL_KEEPS).
The sweep itself is unit-tested without Canvas in
test_canvas_sync_metadata_sidecars.py; these check that a real pull keeps them.
"""
import json
from pathlib import Path

from conftest import PULL_KEEPS, sandbox_pull  # noqa: F401  (used as fixture via import)


def _kept(suffix):
    (rel,) = [r for r in PULL_KEEPS if r.endswith(suffix)]
    return Path(rel)


# ---------------------------------------------------------------------------
# #4 — course_ref/ must survive --pull
# ---------------------------------------------------------------------------

def test_course_ref_survives_pull(sandbox_pull):
    """#4: files in course_ref/ must not be deleted by a full --pull."""
    assert _kept(".txt").exists(), "REGRESSION #4: course_ref/ file was deleted by --pull"


def test_questions_json_survives_pull(sandbox_pull):
    """#4: *.questions.json files in course/ must not be deleted by --pull."""
    assert _kept(".questions.json").exists(), (
        "REGRESSION #4: .questions.json file in course/ was deleted by --pull"
    )


# ---------------------------------------------------------------------------
# #6 — New Quizzes sidecar files must be created on --pull
# ---------------------------------------------------------------------------

def test_new_quiz_sidecar_created(sandbox_pull):
    """#6: NewQuiz entries in the index must have quiz_engine and settings_path."""
    index = sandbox_pull
    new_quizzes = [
        (fp, meta) for fp, meta in index.get("files", {}).items()
        if meta.get("type") == "NewQuiz"
    ]
    assert new_quizzes, "No NewQuiz items found in sandbox — cannot run #6 test"

    for fp, meta in new_quizzes:
        assert meta.get("quiz_engine") == "new_quiz", (
            f"REGRESSION #6: quiz_engine missing from index entry for {fp}"
        )
        settings_path = meta.get("settings_path")
        assert settings_path, (
            f"REGRESSION #6: settings_path missing from index entry for {fp}"
        )
        assert Path(settings_path).exists(), (
            f"REGRESSION #6: sidecar file missing on disk: {settings_path}"
        )
        sidecar = json.loads(Path(settings_path).read_text())
        assert sidecar.get("quiz_engine") == "new_quiz", (
            f"REGRESSION #6: quiz_engine missing inside sidecar {settings_path}"
        )
        assert "settings" in sidecar, (
            f"REGRESSION #6: settings missing inside sidecar {settings_path}"
        )
        assert "items" in sidecar, (
            f"REGRESSION #6: items missing inside sidecar {settings_path}"
        )


def test_new_quiz_sidecar_survives_pull(sandbox_pull):
    """#6: .newquiz.json sidecar files must not be deleted by --pull cleanup."""
    assert _kept(".newquiz.json").exists(), (
        "REGRESSION #6: .newquiz.json sidecar was deleted by --pull cleanup"
    )
