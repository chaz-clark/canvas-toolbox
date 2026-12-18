"""A `.known_names.txt` starts with grader_fetch's "#" header lines. Every reader skips
them: read as names, "AI" and "py" were scrubbed out of the toolkit's own disclosure
tag, so a regrade flagged the earlier comment as someone else's (regression since
2-letter name parts are kept)."""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_deidentify_comments as gdc  # noqa: E402
import grader_fetch as gf  # noqa: E402
import grader_push as gp  # noqa: E402

RECENT = datetime(2026, 12, 1, tzinfo=timezone.utc).isoformat()


def _names_file(tmp_path):
    f = tmp_path / ".known_names.txt"
    gf.update_known_names(f, ["Zaphodina Fakename"])  # writes the default header first
    assert f.read_text(encoding="utf-8").startswith("#")
    return f


def test_the_header_isnt_read_as_names(tmp_path):
    assert gdc.read_known_names(_names_file(tmp_path)) == ["Zaphodina Fakename"]
    assert gdc.read_known_names(tmp_path / "none.txt") == []


@pytest.mark.parametrize("tag", ["ai", "ai-ta", "hybrid", "hybrid-ta"])
def test_a_disclosure_tag_survives_the_scrub_with_the_default_header(tmp_path, tag):
    raw = [{"id": 1, "author_id": 9, "created_at": RECENT,
            "comment": f"Nice work, Zaphodina.\n\n{gp.DISCLOSURE_TAGS[tag]}"}]
    deid = gdc.deidentify_submission_comments(
        raw, owner_user_id=5, role_map={9: "ta"},
        roster=gdc.read_known_names(_names_file(tmp_path)))
    assert gp.without_own_tagged(deid) == []


def test_every_reader_uses_the_shared_one():
    for tool in ("grader_push.py", "grader_deidentify_comments.py"):
        src = (_TOOLS_DIR / tool).read_text(encoding="utf-8")
        assert "namesfile.read_text" not in src, tool
