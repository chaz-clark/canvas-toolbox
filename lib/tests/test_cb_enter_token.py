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

def test_cb_init_never_asks_for_the_token_in_chat(capsys, tmp_path):
    import cb_init
    cb_init._print_credential_next_step(tmp_path)
    out = capsys.readouterr().out.lower()
    assert "ask the instructor in chat" not in out and "write those values into the .env" not in out
    assert "never ask for the token" in out
    assert 'cb_enter_token.py" --popup' in out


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


# --- the popup (the way to enter a token) --------------------------------------

@pytest.fixture
def popup(home, monkeypatch):
    cfg, _ = home
    state = {"answer": FAKE, "works": True}
    monkeypatch.setattr(cet, "ask_in_popup",
                        lambda: (state["answer"], "ok" if state["answer"] else "cancelled"))
    monkeypatch.setattr(cet, "verify_token", lambda t, b: state["works"] and t == FAKE)
    return cfg, state


def test_a_working_token_from_the_popup_is_saved_and_never_shown(popup, capsys):
    cfg, _ = popup
    assert cet.main(["--popup", "--base-url", "https://fake.instructure.com"]) == 0
    assert f"export CANVAS_API_TOKEN={FAKE}\n" in cfg.read_text()
    out = capsys.readouterr().out
    assert FAKE not in out
    assert "Saved" in out and "never shown" in out
    if sys.platform != "win32":
        assert oct(cfg.stat().st_mode & 0o777) == "0o600"


def test_a_token_canvas_rejects_is_not_saved(popup, capsys):
    cfg, state = popup
    state["works"] = False
    assert cet.main(["--popup", "--base-url", "https://fake.instructure.com"]) == 1
    assert not cfg.exists() or FAKE not in cfg.read_text()
    assert "didn't accept" in capsys.readouterr().out


@pytest.mark.parametrize("answer,says", [(None, "closed or left empty"), ("", "closed or left empty"),
                                         ("CANVAS_API_TOKEN=x", "doesn't look like")])
def test_a_cancelled_or_odd_answer_saves_nothing(popup, capsys, answer, says):
    cfg, state = popup
    state["answer"] = answer
    assert cet.main(["--popup", "--base-url", "https://fake.instructure.com"]) == 1
    assert not cfg.exists() and says in capsys.readouterr().out.replace("cancelled, left empty", "closed or left empty")


def test_without_a_popup_the_file_is_the_fallback(home, monkeypatch, capsys):
    monkeypatch.setattr(cet, "ask_in_popup", lambda: (None, "none"))
    assert cet.main(["--popup", "--base-url", "https://fake.instructure.com"]) == 1
    assert "--open instead" in capsys.readouterr().out


def test_the_canvas_address_is_asked_for_first(popup, monkeypatch, capsys):
    cfg, _ = popup
    monkeypatch.setattr(cet, "ask_address_in_popup", lambda: (None, "cancelled"))
    assert cet.main(["--popup"]) == 1
    assert "--base-url" in capsys.readouterr().out and not cfg.exists()
    monkeypatch.setattr(cet, "ask_address_in_popup", lambda: ("https://fake.instructure.com/courses/5", "ok"))
    assert cet.main(["--popup"]) == 0
    assert "CANVAS_BASE_URL=https://fake.instructure.com\n" in cfg.read_text()


def test_no_test_can_open_a_real_window():
    with pytest.raises(pytest.fail.Exception, match="real window"):
        cet.subprocess.run(["osascript", "-e", cet._MAC], capture_output=True)


def test_the_mac_popup_hides_what_is_typed_and_puts_no_token_on_the_command_line(monkeypatch):
    ran = []
    monkeypatch.setattr(cet.sys, "platform", "darwin")
    monkeypatch.setattr(cet.subprocess, "run",
                        lambda cmd, **k: ran.append(cmd) or type("R", (), {"returncode": 0, "stdout": FAKE + "\n"})())
    assert cet.ask_in_popup() == (FAKE, "ok")
    assert ran[0][:3] == ["osascript", "-e", "activate"] and "with hidden answer" in ran[0][4]
    assert 'cancel button "Cancel"' in ran[0][4]
    assert FAKE not in " ".join(ran[0])


def test_every_token_line_gets_the_new_token(popup):
    cfg, _ = popup
    cfg.parent.mkdir(parents=True)
    cfg.write_text("export CANVAS_API_TOKEN=old1\nexport CANVAS_BASE_URL=https://fake.instructure.com\n"
                   "CANVAS_API_TOKEN=old2\n")
    assert cet.main(["--popup"]) == 0
    assert cet._values(cfg)["CANVAS_API_TOKEN"] == FAKE and "old" not in cfg.read_text()


def test_a_different_address_in_the_file_is_refused(popup, capsys):
    cfg, _ = popup
    cfg.parent.mkdir(parents=True)
    cfg.write_text("export CANVAS_BASE_URL=https://other.instructure.com\n")
    assert cet.main(["--popup", "--base-url", "https://fake.instructure.com"]) == 1
    assert "different Canvas address" in capsys.readouterr().out
    assert "CANVAS_API_TOKEN" not in cfg.read_text()


def test_a_popup_that_cant_open_says_so(home, monkeypatch, capsys):
    monkeypatch.setattr(cet, "ask_in_popup", lambda: (None, "failed"))
    assert cet.main(["--popup", "--base-url", "https://fake.instructure.com"]) == 1
    assert "couldn't open" in capsys.readouterr().out


def test_a_token_is_never_written_to_a_file_that_isnt_private(popup, monkeypatch, capsys):
    cfg, _ = popup
    monkeypatch.setattr(cet, "_tighten", lambda p: False)
    assert cet.main(["--popup", "--base-url", "https://fake.instructure.com"]) == 1
    assert FAKE not in cfg.read_text() and "owner-only" in capsys.readouterr().out


def _fake_run(monkeypatch, code, out="", err=""):
    ran = []
    monkeypatch.setattr(cet.subprocess, "run", lambda cmd, **k: ran.append(cmd) or
                        type("R", (), {"returncode": code, "stdout": out, "stderr": err})())
    return ran


def test_mac_cancel_is_a_cancel_and_other_errors_are_a_failure(monkeypatch):
    monkeypatch.setattr(cet.sys, "platform", "darwin")
    _fake_run(monkeypatch, 1, err="execution error: User canceled. (-128)")
    assert cet.ask_in_popup() == (None, "cancelled")
    _fake_run(monkeypatch, 1, err="No user interaction allowed. (-1713)")
    assert cet.ask_in_popup() == (None, "failed")


def test_windows_and_linux_popups_have_the_right_shape(monkeypatch):
    monkeypatch.setattr(cet.sys, "platform", "win32")
    ran = _fake_run(monkeypatch, 0, out=FAKE)
    assert cet.ask_in_popup() == (FAKE, "ok")
    assert ran[0][:4] == ["powershell", "-NoProfile", "-STA", "-Command"]
    assert "UseSystemPasswordChar=$true" in ran[0][4] and FAKE not in " ".join(ran[0])
    monkeypatch.setattr(cet.sys, "platform", "linux")
    monkeypatch.setattr(cet.shutil, "which", lambda n: "/usr/bin/zenity" if n == "zenity" else None)
    ran = _fake_run(monkeypatch, 1)
    assert cet.ask_in_popup() == (None, "cancelled") and ran[0][:2] == ["zenity", "--password"]
    monkeypatch.setattr(cet.shutil, "which", lambda n: None)
    assert cet.ask_in_popup() == (None, "none")
