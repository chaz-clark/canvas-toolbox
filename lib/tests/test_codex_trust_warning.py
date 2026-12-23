"""The session-start check says when Codex hasn't trusted the course folder.

Codex ignores a folder's own `.codex/` settings, rules and hooks until it trusts the
folder, and says so only on its own screen ("Untrusted project-local configuration is
disabled"), so the instructor works without the asks and checks the toolkit put there.
How Codex decides, checked with real runs of codex-cli 0.179 (a throwaway CODEX_HOME):
the folder's own entry in Codex's settings wins, trusted or untrusted; without one, the
entry for its git repository's main folder decides (a worktree's main checkout, or the
repository a subfolder sits in); a trusted parent folder outside the repository doesn't
count, even "/". Keys are real paths, exact.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib" / "tools"))

import update_reminder as ur  # noqa: E402

IN_CODEX = {"CODEX_THREAD_ID": "fake-thread"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A fake home folder with an empty Codex settings folder."""
    h = tmp_path / "home"
    (h / ".codex").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    return h


@pytest.fixture
def course(tmp_path):
    """A course folder (its own git repository) that the toolkit set up for Codex."""
    c = tmp_path / "course"
    (c / ".codex" / "rules").mkdir(parents=True)
    (c / ".git").mkdir()
    return c.resolve()


def _trust(home: Path, *entries: tuple[Path | str, str]) -> None:
    text = "".join(f'[projects."{p}"]\ntrust_level = "{level}"\n\n' for p, level in entries)
    (home / ".codex" / "config.toml").write_text('model = "fake"\n\n' + text, encoding="utf-8")


def test_untrusted_course_folder_in_codex_is_warned(home, course):
    _trust(home, ("/some/other/folder", "trusted"))
    note = ur.codex_trust_note(course, IN_CODEX)
    assert note and "trust this folder in Codex" in note and "restart Codex" in note


def test_the_sentence_for_the_instructor_names_no_paths_or_flags(home, course):
    _trust(home)
    note = ur.codex_trust_note(course, IN_CODEX)
    said = note.split("\n")[1]  # the line to relay; detail for the agent comes after
    assert said.strip() and not any(c in said for c in "/\\`") and "--" not in said
    assert ".codex" not in said and "config" not in said


def test_trusted_course_folder_is_silent(home, course):
    _trust(home, (course, "trusted"))
    assert ur.codex_trust_note(course, IN_CODEX) is None


def test_explicitly_untrusted_course_folder_is_warned(home, course):
    _trust(home, (course, "untrusted"))
    assert ur.codex_trust_note(course, IN_CODEX)


def test_a_trusted_parent_folder_does_not_count(home, course):
    # Real Codex runs: a trusted parent (even "/") left a child folder untrusted.
    _trust(home, (course.parent, "trusted"), ("/", "trusted"))
    assert ur.codex_trust_note(course, IN_CODEX)


def test_course_subfolder_of_a_trusted_repository_is_trusted(home, tmp_path):
    repo = (tmp_path / "repo").resolve()
    (repo / ".git").mkdir(parents=True)
    sub = repo / "fall-course"
    (sub / ".codex").mkdir(parents=True)
    _trust(home, (repo, "trusted"))
    assert ur.codex_trust_note(sub, IN_CODEX) is None
    _trust(home, (repo, "trusted"), (sub, "untrusted"))  # the folder's own entry wins
    assert ur.codex_trust_note(sub, IN_CODEX)


def test_worktree_follows_its_main_checkout_unless_it_has_its_own_entry(home, tmp_path):
    main = (tmp_path / "main").resolve()
    subprocess.run(["git", "init", "-q", str(main)], check=True)
    subprocess.run(["git", "-C", str(main), "-c", "user.email=a@b.invalid", "-c", "user.name=x",
                    "commit", "-q", "--allow-empty", "-m", "start"], check=True)
    wt = (tmp_path / "wt").resolve()
    subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", str(wt)], check=True)
    (wt / ".codex").mkdir()
    _trust(home, (main, "trusted"))
    assert ur.codex_trust_note(wt, IN_CODEX) is None
    _trust(home, (main, "untrusted"), (wt, "trusted"))
    assert ur.codex_trust_note(wt, IN_CODEX) is None
    _trust(home, (main, "trusted"), (wt, "untrusted"))
    assert ur.codex_trust_note(wt, IN_CODEX)


def test_codex_home_setting_is_followed(home, course, tmp_path, monkeypatch):
    other = tmp_path / "other-codex"
    other.mkdir()
    (other / "config.toml").write_text(f'[projects."{course}"]\ntrust_level = "trusted"\n',
                                       encoding="utf-8")
    _trust(home)  # the default folder doesn't trust it; CODEX_HOME's does
    assert ur.codex_trust_note(course, {**IN_CODEX, "CODEX_HOME": str(other)}) is None


def test_silent_outside_codex(home, course):
    _trust(home)
    assert ur.codex_trust_note(course, {}) is None


def test_silent_without_codex_files_in_the_course_folder(home, course):
    _trust(home)
    (course / ".codex" / "rules").rmdir()
    (course / ".codex").rmdir()
    assert ur.codex_trust_note(course, IN_CODEX) is None


def test_no_codex_settings_file_means_no_folder_is_trusted(home, course):
    # Codex writes a folder's trust into this file; without it, nothing is trusted.
    assert not (home / ".codex" / "config.toml").exists()
    assert ur.codex_trust_note(course, IN_CODEX)


def test_settings_that_exist_but_cannot_be_read_are_silent(home, course):
    (home / ".codex" / "config.toml").mkdir()  # there, but reading it fails (not missing)
    assert ur.codex_trust_note(course, IN_CODEX) is None


@pytest.mark.parametrize("text", ["[projects\nnot toml = = =", "projects = 3\n",
                                  '[projects."/x"]\ntrust_level = 5\n', "\xff"])
def test_unparseable_codex_settings_are_silent(home, course, text):
    cfg = home / ".codex" / "config.toml"
    cfg.write_bytes(text.encode("latin-1") if text == "\xff" else text.encode("utf-8"))
    note = ur.codex_trust_note(course, IN_CODEX)
    if text == '[projects."/x"]\ntrust_level = 5\n':
        assert note  # readable settings that don't trust the course folder
    else:
        assert note is None


def test_session_start_prints_the_note_and_check_does_not(home, course, monkeypatch, capsys):
    _trust(home)
    monkeypatch.chdir(course)
    monkeypatch.setenv("CODEX_THREAD_ID", "fake-thread")
    assert ur.main(["--session-start"]) == 0
    assert "trust this folder in Codex" in capsys.readouterr().out
    assert ur.main(["--check"]) == 0
    assert capsys.readouterr().out == ""


def test_session_start_never_fails_on_a_broken_check(home, course, monkeypatch, capsys):
    monkeypatch.chdir(course)
    monkeypatch.setenv("CODEX_THREAD_ID", "fake-thread")

    def boom(*_a, **_k):
        raise RuntimeError("unexpected")
    monkeypatch.setattr(ur, "_codex_trusts", boom)
    assert ur.main(["--session-start"]) == 0
    assert capsys.readouterr().out == ""
