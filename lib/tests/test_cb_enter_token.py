"""Tests — the Canvas token is pasted into its settings file, never into chat (#462).

cb_init told the agent to ask the instructor for their token IN CHAT and write it
into .env, so the token passed through the AI and its logs, and sat in a file the
agent can read. cb_enter_token opens the settings file the agent can't read
(~/.canvas/config, guarded by grade_guardian) in the plain system editor, for the
instructor to paste into; then checks the token works without ever printing it.
Every token here is fake and built at runtime.
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import cb_enter_token as cet  # noqa: E402

FAKE = "1234" + "~" + "Fk" * 32


@pytest.fixture
def home(tmp_path, monkeypatch):
    cfg = tmp_path / ".canvas" / "config"
    monkeypatch.setattr(cet, "GLOBAL_CONFIG", cfg)
    opened = []
    monkeypatch.setattr(cet, "open_in_plain_editor", lambda p: opened.append(p) or "TextEdit")
    return cfg, opened


def test_open_makes_the_file_with_an_empty_token_line_and_opens_it(home, capsys):
    cfg, opened = home
    assert cet.main(["--open", "--base-url", "https://fake.instructure.com"]) == 0
    text = cfg.read_text()
    assert "export CANVAS_API_TOKEN=\n" in text
    assert "export CANVAS_BASE_URL=https://fake.instructure.com\n" in text
    assert opened == [cfg]
    if sys.platform != "win32":
        assert oct(cfg.stat().st_mode & 0o777) == "0o600"
    out = capsys.readouterr().out
    assert "not in chat" in out.lower() and "done" in out.lower()


def test_open_keeps_what_is_already_there_and_never_prints_it(home, capsys):
    cfg, opened = home
    cfg.parent.mkdir(parents=True)
    cfg.write_text(f"export CANVAS_API_TOKEN={FAKE}\nexport CANVAS_BASE_URL=https://fake.instructure.com\n")
    assert cet.main(["--open"]) == 0
    assert FAKE in cfg.read_text() and opened == [cfg]
    assert FAKE not in capsys.readouterr().out


def test_check_says_it_works_without_the_value(home, monkeypatch, capsys):
    cfg, _ = home
    cfg.parent.mkdir(parents=True)
    cfg.write_text(f"export CANVAS_API_TOKEN={FAKE}\nexport CANVAS_BASE_URL=https://fake.instructure.com\n")
    monkeypatch.setattr(cet, "verify_token", lambda t, b: t == FAKE)
    assert cet.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert "works" in out and FAKE not in out


def test_check_says_what_to_do_when_canvas_refuses(home, monkeypatch, capsys):
    cfg, _ = home
    cfg.parent.mkdir(parents=True)
    cfg.write_text(f"export CANVAS_API_TOKEN={FAKE}\nexport CANVAS_BASE_URL=https://fake.instructure.com\n")
    monkeypatch.setattr(cet, "verify_token", lambda t, b: False)
    assert cet.main(["--check"]) == 1
    out = capsys.readouterr().out
    assert "didn't accept" in out and FAKE not in out


def test_check_with_nothing_pasted_yet(home, capsys):
    cfg, _ = home
    cfg.parent.mkdir(parents=True)
    cfg.write_text("export CANVAS_API_TOKEN=\nexport CANVAS_BASE_URL=https://fake.instructure.com\n")
    assert cet.main(["--check"]) == 1
    assert "empty" in capsys.readouterr().out


def test_the_plain_editor_is_never_the_ai_editor(monkeypatch, tmp_path):
    # VS Code's AI extension can see open files, so the token file opens elsewhere.
    ran = []
    monkeypatch.setattr(cet.subprocess, "run", lambda cmd, **k: ran.append(cmd))
    monkeypatch.setattr(cet.sys, "platform", "darwin")
    cet.open_in_plain_editor(tmp_path / "config")
    assert ran and ran[0][:2] == ["open", "-e"] and "code" not in ran[0]


# --- cb_init no longer asks for the token in chat -----------------------------

def test_cb_init_never_asks_for_the_token_in_chat(capsys):
    import cb_init
    cb_init._print_credential_next_step()
    out = capsys.readouterr().out.lower()
    assert "ask the instructor in chat" not in out and "write those values into the .env" not in out
    assert "never ask for the token" in out
    assert "cb_enter_token.py --open" in out


def test_cb_init_won_t_write_an_env_git_would_publish(tmp_path, monkeypatch):
    import subprocess
    import cb_init
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert cb_init.env_is_git_ignored(tmp_path / ".env") is False
    (tmp_path / ".gitignore").write_text(".env\n")
    assert cb_init.env_is_git_ignored(tmp_path / ".env") is True
    assert cb_init.ensure_env_ignored(tmp_path / ".env") in ("already", "added")
    (tmp_path / ".gitignore").write_text("")
    assert cb_init.ensure_env_ignored(tmp_path / ".env") == "added"
    assert cb_init.env_is_git_ignored(tmp_path / ".env") is True


def test_a_canvas_address_without_https_is_checked_not_crashed(monkeypatch):
    # The documented .env form is "school.instructure.com" (found on a real machine).
    import cb_secure_token
    seen = []

    class _Resp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(cb_secure_token.urllib.request, "urlopen",
                        lambda req, timeout: seen.append(req.full_url) or _Resp())
    assert cb_secure_token.verify_token(FAKE, "fake.instructure.com") is True
    assert seen == ["https://fake.instructure.com/api/v1/users/self"]


def test_open_adds_only_whats_missing_and_keeps_every_other_line(home):
    cfg, _ = home
    cfg.parent.mkdir(parents=True)
    cfg.write_text("# my notes\nexport OTHER_TOOL_KEY=keepme\nCANVAS_BASE_URL=\n")
    cet.main(["--open", "--base-url", "https://fake.instructure.com"])
    text = cfg.read_text()
    assert "# my notes\n" in text and "export OTHER_TOOL_KEY=keepme\n" in text
    assert "export CANVAS_BASE_URL=https://fake.instructure.com" in text
    assert text.count("CANVAS_BASE_URL") == 1 and "export CANVAS_API_TOKEN=\n" in text


def test_a_half_pasted_token_is_never_rewritten(home):
    cfg, _ = home
    cfg.parent.mkdir(parents=True)
    odd = 'export CANVAS_API_TOKEN="' + FAKE + "\nexport CANVAS_BASE_URL=https://fake.instructure.com\n"
    cfg.write_text(odd)
    cet.main(["--open"])
    assert cfg.read_text() == odd


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_an_existing_readable_file_is_made_owner_only(home):
    cfg, _ = home
    cfg.parent.mkdir(parents=True)
    cfg.write_text(f"export CANVAS_API_TOKEN={FAKE}\nexport CANVAS_BASE_URL=https://fake.instructure.com\n")
    os.chmod(cfg, 0o644)
    cet.main(["--open"])
    assert oct(cfg.stat().st_mode & 0o777) == "0o600"


def test_linux_picks_a_plain_editor_never_code(monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(cet.sys, "platform", "linux")
    monkeypatch.setattr(cet.shutil, "which", lambda n: "/usr/bin/" + n if n in ("code", "gedit") else None)
    monkeypatch.setattr(cet.subprocess, "Popen", lambda cmd, **k: started.append(cmd))
    assert cet.open_in_plain_editor(tmp_path / "config") == "gedit"
    assert started[0][0] == "gedit"


def test_with_no_plain_editor_the_location_is_given(home, monkeypatch, capsys):
    cfg, _ = home
    monkeypatch.setattr(cet, "open_in_plain_editor", lambda p: "")
    cet.main(["--open"])
    assert str(cfg) in capsys.readouterr().out
