"""#847: Codex reads a course folder's whole AGENTS.md.

Codex reads only the first 32 KiB by default and cuts the rest, the course's own
section. A folder Codex trusts can raise the limit in its .codex/config.toml (checked
with a real Codex run, recorded on #847). Setup and every toolkit update add the
setting when the course uses Codex. The rest of the file is kept byte for byte, a
file that can't be read for sure is left alone, and Codex never gets a file it can't
read. Fake data only.
"""
import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "lib" / "tools"
sys.path.insert(0, str(TOOLS))
import allow_learning  # noqa: E402
import course_agents_md as c  # noqa: E402


@pytest.fixture
def codex(monkeypatch):
    monkeypatch.setattr(allow_learning, "uses_codex", lambda root: True)


def _write(root, data: bytes):
    (root / ".codex").mkdir(exist_ok=True)
    (root / c.CODEX_CONFIG).write_bytes(data)


def _raw(root):
    return (root / c.CODEX_CONFIG).read_bytes()


def test_a_course_that_doesnt_use_codex_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(allow_learning, "uses_codex", lambda root: False)
    assert c.ensure_codex_doc_limit(tmp_path, True) == "not used"
    assert not (tmp_path / ".codex").exists()
    assert c.describe_codex_doc_limit("not used") == ""


def test_the_setting_is_added_and_codex_reads_the_whole_file(tmp_path, codex):
    assert c.ensure_codex_doc_limit(tmp_path, False) == "would be added"
    assert not (tmp_path / c.CODEX_CONFIG).exists()
    assert c.ensure_codex_doc_limit(tmp_path, True) == "added"
    assert tomllib.loads(_raw(tmp_path).decode())["project_doc_max_bytes"] == c.CODEX_DOC_LIMIT
    assert c.codex_doc_limit(tmp_path) == 96 * 1024
    assert c.ensure_codex_doc_limit(tmp_path, True) == "present"


@pytest.mark.parametrize("mine", [
    b'model = "fake-model"\n\n[features]\nfake_flag = true\n',
    b'model = "fake"\r\n\r\n[features]\r\nfake_flag = true\r\n',           # Windows line endings
    b'\xef\xbb\xbfmodel = "fake"\n[features]\nx = 1\n',                    # a BOM (Notepad)
    b'notify = [\n["fake", "list"],\n]\nmodel = "fake"\n',                  # a line starting with [
    b'# only a comment\n',
])
def test_the_courses_other_codex_settings_are_kept_byte_for_byte(tmp_path, codex, mine):
    _write(tmp_path, mine)
    before = tomllib.loads(mine.removeprefix(b"\xef\xbb\xbf").decode())
    assert c.ensure_codex_doc_limit(tmp_path, True) == "added"
    raw = _raw(tmp_path)
    body = mine.removeprefix(b"\xef\xbb\xbf")
    assert raw.endswith(body) and raw.startswith(mine[:3] if mine.startswith(b"\xef") else b"#")
    after = tomllib.loads(raw.removeprefix(b"\xef\xbb\xbf").decode())
    assert after == {**before, "project_doc_max_bytes": c.CODEX_DOC_LIMIT}
    if b"\r\n" in mine:
        assert b"\n" not in raw.replace(b"\r\n", b"")


@pytest.mark.parametrize("mine,limit", [
    (b"project_doc_max_bytes = 65536\n", 65536),
    (b'"project_doc_max_bytes" = 65536\n', 65536),                          # a quoted key
    (b"project_doc_max_bytes = 65_536\n", 65536),                           # digits grouped
    (b"notify = [\n[1],\n]\nproject_doc_max_bytes = 70000\n", 70000),       # after a [ line
])
def test_a_value_the_course_already_set_is_kept(tmp_path, codex, mine, limit):
    _write(tmp_path, mine)
    assert c.ensure_codex_doc_limit(tmp_path, True) == "present"
    assert _raw(tmp_path) == mine
    assert c.codex_doc_limit(tmp_path) == limit


def test_the_key_inside_a_table_doesnt_count(tmp_path, codex):
    _write(tmp_path, b"[profiles.fake]\nproject_doc_max_bytes = 1\n")
    assert c.codex_doc_limit(tmp_path) == c.CODEX_BUDGET_BYTES
    assert c.ensure_codex_doc_limit(tmp_path, True) == "added"
    assert tomllib.loads(_raw(tmp_path).decode())["project_doc_max_bytes"] == c.CODEX_DOC_LIMIT


@pytest.mark.parametrize("bad", [b"this is = = not toml\n", b"\xff\xfe not utf-8"])
def test_a_settings_file_that_cant_be_read_is_left_alone(tmp_path, codex, bad):
    _write(tmp_path, bad)
    assert c.ensure_codex_doc_limit(tmp_path, True) == "unreadable"
    assert _raw(tmp_path) == bad
    assert "left alone" in c.describe_codex_doc_limit("unreadable")


def test_the_size_warning_uses_the_folders_own_limit(tmp_path, codex):
    (tmp_path / "AGENTS.md").write_text("x" * 40_000, encoding="utf-8")
    assert "Codex reads only the first 32,768" in c.size_warning(tmp_path)
    assert c.size_warning(tmp_path, c.CODEX_DOC_LIMIT) is None  # a preview of the update
    c.ensure_codex_doc_limit(tmp_path, True)
    assert c.size_warning(tmp_path) is None
    (tmp_path / "AGENTS.md").write_text("x" * 100_000, encoding="utf-8")
    assert "Codex reads only the first 98,304" in c.size_warning(tmp_path)


def test_the_status_line_says_it_needs_codex_to_trust_the_folder():
    for status in ("added", "present", "would be added"):
        assert "once Codex trusts this course folder" in c.describe_codex_doc_limit(status)


@pytest.mark.parametrize("tool", ["cb_update.py", "cb_flatten.py", "cb_init.py"])
def test_setup_and_both_updates_add_the_setting_before_the_size_warning(tool):
    src = (TOOLS / tool).read_text(encoding="utf-8")
    add = src.find("ensure_codex_doc_limit(")
    warn = [m.start() for m in re.finditer(r"size_warning\(", src) if m.start() > add]
    assert add != -1 and warn, f"{tool} must add the Codex setting, then check the size"
