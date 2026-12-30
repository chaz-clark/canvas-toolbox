"""Tier 1 unit tests — cb_init pure-logic helpers + ONE tmp-repo integration test.

Source: lib/tools/cb_init.py (Sprint 2 — one-command bootstrap).

Coverage strategy per decision E (a+c):
  - Pure-logic helpers (detect_mode_from_remote, env_stub_content,
    parse_canvas_self_name, stub_is_filled) are unit-tested deterministically.
  - ONE end-to-end integration test runs `cb_init.py --check` against a
    fresh tmp git repo, asserting the full 8-step dry-run prints all
    steps without writing anything.

The subprocess-touching helpers (is_uv_installed, uv_has_python,
is_playwright_chromium_installed, is_pre_commit_installed,
smoke_test_canvas) are deliberately NOT unit-tested — they're thin
wrappers around `shutil.which` / `subprocess.run` / a network call; the
integration test exercises the wiring.
"""
import subprocess
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import cb_init  # noqa: E402
from cb_init import (  # noqa: E402
    detect_mode_from_remote,
    env_stub_content,
    parse_canvas_self_name,
    step_10_gitignore,
    step_11_canvas_sync,
    step_12_generate_agents_md,
    stub_is_filled,
    _install_guardian_hook,
)


# ---------------------------------------------------------------------------
# _install_guardian_hook — must NOT install a hook whose script isn't there
# ---------------------------------------------------------------------------

def test_guardian_hook_skipped_when_no_vendored_toolkit(tmp_path, capsys):
    """Standalone / non-course layout: no `canvas-toolbox/lib/tools/grade_guardian.py`
    under the root, so the hook must be SKIPPED — installing it there is what bricked
    the session (path pointed at a missing script)."""
    _install_guardian_hook(course_root=tmp_path, check_only=False)
    assert not (tmp_path / ".claude" / "settings.json").exists()  # nothing written
    assert "skipped" in capsys.readouterr().out.lower()


def test_guardian_hook_installed_when_vendored_toolkit_present(tmp_path):
    """Course layout: the vendored guardian exists → the hook IS wired in."""
    g = tmp_path / "canvas-toolbox" / "lib" / "tools" / "grade_guardian.py"
    g.parent.mkdir(parents=True)
    g.write_text("# vendored guardian\n", encoding="utf-8")
    _install_guardian_hook(course_root=tmp_path, check_only=False)
    settings = tmp_path / ".claude" / "settings.json"
    assert settings.exists()
    assert "grade_guardian" in settings.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# detect_mode_from_remote
# ---------------------------------------------------------------------------

def test_detect_maintainer_ssh_remote():
    assert detect_mode_from_remote("git@github.com:chaz-clark/canvas-toolbox.git") == "maintainer"


def test_detect_maintainer_https_remote():
    assert detect_mode_from_remote("https://github.com/chaz-clark/canvas-toolbox.git") == "maintainer"


def test_detect_maintainer_no_dot_git_suffix():
    """Some clones don't include the .git suffix on the origin URL."""
    assert detect_mode_from_remote("https://github.com/chaz-clark/canvas-toolbox") == "maintainer"


def test_detect_adopter_when_origin_differs():
    assert detect_mode_from_remote("git@github.com:smithu/ds250-master.git") == "adopter"


def test_detect_adopter_when_remote_empty():
    """No git repo / no origin / git missing → safe default of adopter."""
    assert detect_mode_from_remote("") == "adopter"


def test_detect_adopter_when_fork_uses_different_owner():
    """A fork that's NOT under chaz-clark should be adopter, even though
    the repo name matches."""
    assert detect_mode_from_remote("https://github.com/other-uni/canvas-toolbox.git") == "adopter"


# ---------------------------------------------------------------------------
# env_stub_content + stub_is_filled
# ---------------------------------------------------------------------------

def test_env_stub_lists_required_fields():
    """The stub MUST surface the two required fields by name."""
    stub = env_stub_content()
    assert "CANVAS_API_TOKEN=" in stub
    assert "CANVAS_BASE_URL=" in stub


@pytest.mark.parametrize("key", [
    "CANVAS_TIMEZONE",       # DST-correct .imscc date shifting
    "CANVAS_MODE",           # online/offline — the no-token path
    "MASTER_COURSE_ID",      # blueprint_sync needs it
    "BLUEPRINT_COURSE_ID",
    "PROTECTED_COURSE_IDS",  # course ids the toolkit must never write to
])
def test_env_stub_carries_keys_the_hardcoded_copy_had_lost(key):
    """cb_init used to write its own hardcoded stub, four keys behind
    .env.example. An operator never saw these, so never set them — and a
    missing CANVAS_TIMEZONE silently shifts due dates across a DST boundary.
    Reading the template at write-time is what keeps them from drifting."""
    assert key in env_stub_content()


def test_env_stub_reads_the_injected_template(tmp_path):
    t = tmp_path / ".env.example"
    t.write_text("CANVAS_API_TOKEN=\nSENTINEL_KEY=\n", encoding="utf-8")
    assert "SENTINEL_KEY=" in env_stub_content(t)


def test_env_stub_falls_back_when_template_is_missing(tmp_path):
    """A partial vendored checkout must still yield a usable .env — halting
    for two required values beats crashing during setup."""
    stub = env_stub_content(tmp_path / "does-not-exist.example")
    assert "CANVAS_API_TOKEN=" in stub
    assert "CANVAS_BASE_URL=" in stub


def test_env_stub_falls_back_when_template_is_empty(tmp_path):
    t = tmp_path / ".env.example"
    t.write_text("   \n\n", encoding="utf-8")
    assert "CANVAS_API_TOKEN=" in env_stub_content(t)


def test_scaffold_template_is_the_same_file_not_a_copy():
    """Two .env.example files drifted apart once already — scaffold's had
    PROTECTED_COURSE_IDS, root's had CANVAS_TIMEZONE/CANVAS_MODE, and cb_init
    shipped a third version thinner than both. One file, two names."""
    root = Path(__file__).resolve().parent.parent.parent
    a = (root / ".env.example").read_text(encoding="utf-8")
    b = (root / "scaffold" / ".env.example").read_text(encoding="utf-8")
    assert a == b


def test_stub_is_filled_false_for_fresh_stub():
    """A freshly-written stub has both required values blank → NOT filled."""
    assert stub_is_filled(env_stub_content()) is False


def test_stub_is_filled_true_when_both_required_set():
    """Only TOKEN + BASE_URL are required (COURSE_ID is optional —
    tools accept --course-id per-command)."""
    text = (
        "CANVAS_API_TOKEN=abc123\n"
        "CANVAS_BASE_URL=https://institution.instructure.com\n"
    )
    assert stub_is_filled(text) is True


def test_stub_is_filled_false_when_base_url_missing():
    text = "CANVAS_API_TOKEN=abc123\n"
    assert stub_is_filled(text) is False


def test_stub_is_filled_false_when_token_missing():
    text = "CANVAS_BASE_URL=https://institution.instructure.com\n"
    assert stub_is_filled(text) is False


def test_stub_is_filled_true_even_without_course_id():
    """The real-world case: an adopter who works across multiple courses
    has TOKEN + BASE_URL + SANDBOX_ID set but leaves COURSE_ID blank,
    passing it per-command via --course-id."""
    text = (
        "CANVAS_API_TOKEN=abc123\n"
        "CANVAS_BASE_URL=https://institution.instructure.com\n"
        "CANVAS_SANDBOX_ID=999\n"
    )
    assert stub_is_filled(text) is True


def test_stub_is_filled_ignores_comment_lines():
    """Lines starting with # should not be treated as set values, even if
    they're a commented-out version of the key."""
    text = (
        "# CANVAS_API_TOKEN=fake-from-comment\n"
        "CANVAS_API_TOKEN=\n"
        "CANVAS_BASE_URL=https://...\n"
    )
    # Actual CANVAS_API_TOKEN is blank, so not filled.
    assert stub_is_filled(text) is False


def test_stub_is_filled_strips_surrounding_quotes():
    text = (
        'CANVAS_API_TOKEN="abc"\n'
        "CANVAS_BASE_URL='https://...'\n"
    )
    assert stub_is_filled(text) is True


def test_stub_is_filled_ignores_unrelated_keys():
    """Other keys (FOO=bar, CANVAS_SANDBOX_ID, GH_TOKEN) don't affect the check."""
    text = (
        "FOO=bar\n"
        "GH_TOKEN=ghp_xxx\n"
        "CANVAS_SANDBOX_ID=999\n"
        "CANVAS_API_TOKEN=token\n"
        "CANVAS_BASE_URL=url\n"
    )
    assert stub_is_filled(text) is True


# ---------------------------------------------------------------------------
# parse_canvas_self_name
# ---------------------------------------------------------------------------

def test_parse_canvas_self_returns_name():
    assert parse_canvas_self_name({"name": "Alice Smith"}) == "Alice Smith"


def test_parse_canvas_self_falls_back_to_short_name():
    """When `name` is absent, fall back to `short_name`."""
    assert parse_canvas_self_name({"short_name": "Alice"}) == "Alice"


def test_parse_canvas_self_handles_missing_fields():
    assert parse_canvas_self_name({}) == "(no name)"


def test_parse_canvas_self_handles_non_dict():
    """Defensive: pass garbage and don't crash."""
    assert parse_canvas_self_name(None) == "(no name)"
    assert parse_canvas_self_name([]) == "(no name)"
    assert parse_canvas_self_name("string") == "(no name)"


# ---------------------------------------------------------------------------
# Integration test — --check mode against a fresh tmp git repo
# ---------------------------------------------------------------------------

def test_check_mode_against_tmp_repo(tmp_path):
    """End-to-end smoke: cb_init.py --check --mode adopter --skip-playwright
    against a fresh git repo. Asserts ALL 13 step labels print + no .env
    is written. Catches "I forgot to wire step X into the dispatch."

    --check mode is designed to continue past failures so the operator
    sees the full plan; the dispatch loop honors that. This test relies
    on that behavior.
    """
    # Set up a fresh git repo (no origin, no commits).
    r = subprocess.run(
        ["git", "init", "-q"], cwd=tmp_path, capture_output=True, text=True,
    )
    assert r.returncode == 0, f"git init failed: {r.stderr}"

    cb_init_path = _TOOLS_DIR / "cb_init.py"
    result = subprocess.run(
        [sys.executable, str(cb_init_path),
         "--check", "--mode", "adopter", "--skip-playwright", "--yes"],
        cwd=tmp_path,
        capture_output=True, text=True, timeout=30,
    )
    out = result.stdout + result.stderr

    # Every step label must appear (catches the dispatch-wiring class of bugs).
    # Derive the total from the output rather than hardcoding it, so adding a
    # cb-init step never silently breaks this test again (it went 13→14 in
    # v1.6.1 and this assertion wasn't updated).
    import re
    totals = set(re.findall(r"Step \d+/(\d+):", out))
    assert len(totals) == 1, f"inconsistent step totals {totals} in output:\n{out}"
    total = int(totals.pop())
    for i in range(1, total + 1):
        assert f"Step {i}/{total}:" in out, (
            f"step {i} missing from --check output. Full output:\n{out}"
        )

    # In --check mode, no .env should be written
    assert not (tmp_path / ".env").exists(), (
        ".env was written despite --check mode"
    )

    # --check should print the mode + the cwd
    assert "adopter" in out
    assert "--check" in out

    # Exit code: 0 since --check keeps going past would-do-work steps
    assert result.returncode == 0, (
        f"cb-init --check should exit 0; got {result.returncode}\n{out}"
    )


# ---------------------------------------------------------------------------
# Credentials: don't stop a setup to ask for something the machine already has,
# and never address the halt message to a human at a terminal.
# ---------------------------------------------------------------------------

def test_credentials_resolve_when_both_present(monkeypatch, tmp_path):
    monkeypatch.setenv("CANVAS_API_TOKEN", "tok")
    monkeypatch.setenv("CANVAS_BASE_URL", "https://x.instructure.com")
    resolved, where = cb_init.credentials_already_resolve(tmp_path)
    assert resolved is True
    assert where


def test_credentials_do_not_resolve_when_token_missing(monkeypatch, tmp_path):
    """GLOBAL_CONFIG is repointed at an empty path — without that this reads the
    DEVELOPER's real ~/.canvas/config and passes for the wrong reason (the same
    hazard test_env_loader.py documents)."""
    import _env_loader
    monkeypatch.setattr(_env_loader, "GLOBAL_CONFIG", tmp_path / "nope")
    monkeypatch.delenv("CANVAS_API_TOKEN", raising=False)
    monkeypatch.setenv("CANVAS_BASE_URL", "https://x.instructure.com")
    assert cb_init.credentials_already_resolve(tmp_path)[0] is False


def test_step3_is_a_noop_when_credentials_already_resolve(tmp_path, monkeypatch, capsys):
    """#288 put the token in ~/.canvas/config so it's set ONCE for N courses.
    The toolkit's own copy (maintainer mode) needs no .env then; a course
    folder still gets one for its settings (#693, test below)."""
    monkeypatch.setenv("CANVAS_API_TOKEN", "tok")
    monkeypatch.setenv("CANVAS_BASE_URL", "https://x.instructure.com")
    assert cb_init.step_3_env_stub(
        course_root=tmp_path, auto_yes=True, check_only=False, mode="maintainer") is True
    assert not (tmp_path / ".env").exists()          # nothing written
    assert "no .env needed" in capsys.readouterr().out


def test_a_second_course_gets_its_settings_file_and_carries_on(tmp_path, monkeypatch, capsys):
    """#693: the token is already in the token file, but the course still needs
    its own .env (for its course id), so setup writes it and goes on."""
    monkeypatch.setenv("CANVAS_API_TOKEN", "tok")
    monkeypatch.setenv("CANVAS_BASE_URL", "https://x.instructure.com")
    assert cb_init.step_3_env_stub(
        course_root=tmp_path, auto_yes=True, check_only=False) is True
    assert (tmp_path / ".env").read_text() == cb_init.env_stub_content()
    out = capsys.readouterr().out
    assert "the token stays there, not in .env" in out
    assert "NEXT STEP" not in out


def test_step9_points_at_files_that_exist(capsys):
    cb_init.step_9_surface_docs(mode="adopter")
    out = capsys.readouterr().out
    assert "docs/grading-readme.md" in out
    assert (cb_init.REPO_ROOT / "docs" / "grading-readme.md").is_file()
    assert "Run a course health audit" in out


def test_credential_next_step_is_addressed_to_the_agent(capsys):
    """AGENTS.md: never hand an instructor a terminal command, an editor, or a
    file to fill in. cb_init is run BY an agent on their behalf, so the halt
    message has to tell the AGENT what to do — it used to say 'edit it —
    VS Code / vim / nano', which the agent relayed verbatim.
    #462: the one thing the instructor does by hand is paste the token into its
    own file, which the agent opens for them; the token never goes through chat."""
    cb_init._print_credential_next_step(Path("/nonexistent-course"))
    out = capsys.readouterr().out
    assert "FOR THE AGENT" in out
    assert 'cb_enter_token.py" --popup' in out
    assert "NEVER ask for the token itself" in out
    for banned in ("vim", "nano", "open a terminal", "copy-paste"):
        assert banned not in out.lower(), f"still tells the human to {banned!r}"


@pytest.mark.parametrize("banned", ["vim", "nano", "copy-paste", "copy and paste"])
def test_no_cb_init_message_sends_the_instructor_to_a_terminal(banned):
    """Guard against the whole class: a reviewer adding a friendly 'just run
    this in your terminal' line reintroduces the No-Go the audience rule bans."""
    src = (Path(__file__).resolve().parent.parent / "tools" / "cb_init.py").read_text(
        encoding="utf-8")
    printed = "\n".join(ln for ln in src.splitlines() if "print(" in ln)
    assert banned not in printed.lower(), f"cb_init prints {banned!r} at the operator"


# ---------------------------------------------------------------------------
# steps 10/11/12 — mode-based gating (#317 follow-up)
#
# WHY THIS EXISTS: these used to gate on `is_subdir` alone, which meant a v2
# FLAT adopter ("not nested" but a real course) was treated exactly like the
# maintainer's own standalone toolkit dev repo — silently getting no course
# .gitignore, no Canvas sync, no course AGENTS.md content at all. `mode`
# (from detect_mode_from_remote) is the actual signal for "is this the
# maintainer's own repo"; these three steps now gate on that instead.
# ---------------------------------------------------------------------------

def test_step_10_skips_for_maintainer_regardless_of_is_subdir(tmp_path, capsys):
    for is_subdir in (True, False):
        ok = step_10_gitignore(course_root=tmp_path, is_subdir=is_subdir,
                               mode="maintainer", check_only=False)
        assert ok and not (tmp_path / ".gitignore").exists()
        assert "Maintainer mode" in capsys.readouterr().out


def test_step_10_runs_for_flat_adopter_not_just_nested(tmp_path):
    """The bug: flat ("not nested") used to be treated as standalone/skip."""
    ok = step_10_gitignore(course_root=tmp_path, is_subdir=False, mode="adopter",
                           check_only=False)
    assert ok
    content = (tmp_path / ".gitignore").read_text(encoding="utf-8")
    assert "canvas-copy/" in content and "grading/" in content  # new names (#827)
    assert "canvas-toolbox/" not in content  # no such folder in flat layout


def test_step_10_nested_adopter_still_ignores_the_nested_folder(tmp_path):
    ok = step_10_gitignore(course_root=tmp_path, is_subdir=True, mode="adopter",
                           check_only=False)
    assert ok
    content = (tmp_path / ".gitignore").read_text(encoding="utf-8")
    assert "canvas-toolbox/" in content


def test_step_11_skips_for_maintainer_only(capsys):
    ok = step_11_canvas_sync(course_root=Path("/nonexistent"), is_subdir=False,
                             mode="maintainer", check_only=False)
    assert ok
    assert "Maintainer mode" in capsys.readouterr().out


def test_step_11_runs_uv_with_explicit_project_root(monkeypatch, tmp_path):
    """#329/#330: `cwd=course_root` has no pyproject.toml in the documented
    clone-in-subdirectory layout, so a bare `uv run` there resolves no project
    and silently falls back to system Python missing python-dotenv. `--project
    REPO_ROOT` pins uv to the toolkit's own project regardless of cwd."""
    seen = {}

    def fake_run_subprocess(args, *, cwd=None, timeout=None):
        seen["args"] = args
        seen["cwd"] = cwd
        return True

    monkeypatch.setattr(cb_init, "run_subprocess", fake_run_subprocess)
    (tmp_path / ".env").write_text("CANVAS_COURSE_ID=12345\n")
    ok = step_11_canvas_sync(course_root=tmp_path, is_subdir=True,
                             mode="adopter", check_only=False)
    assert ok
    assert seen["args"][:4] == ["uv", "run", "--project", str(cb_init.REPO_ROOT)]
    assert seen["cwd"] == tmp_path


def test_step_12_skips_for_maintainer(tmp_path, capsys):
    ok = step_12_generate_agents_md(course_root=tmp_path, is_subdir=False,
                                    mode="maintainer", check_only=False)
    assert ok and not (tmp_path / "AGENTS.md").exists()
    assert "Maintainer mode" in capsys.readouterr().out


def test_step_12_flat_adopter_confirms_cb_flatten_already_wrote_it(tmp_path, capsys):
    """Flat: cb_flatten.py owns AGENTS.md (constitution + course content merged
    together). step_12 must not try to write a second, competing stub."""
    (tmp_path / "AGENTS.md").write_text("constitution + course half", encoding="utf-8")
    ok = step_12_generate_agents_md(course_root=tmp_path, is_subdir=False,
                                    mode="adopter", check_only=False)
    assert ok
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == "constitution + course half"
    assert "written by cb_flatten.py" in capsys.readouterr().out


def test_step_12_flat_adopter_missing_agents_md_tells_operator_to_run_cb_flatten(tmp_path, capsys):
    ok = step_12_generate_agents_md(course_root=tmp_path, is_subdir=False,
                                    mode="adopter", check_only=False)
    assert not ok
    assert "cb_flatten.py" in capsys.readouterr().out


def test_step_12_nested_adopter_writes_the_rules_then_the_course_section(tmp_path):
    """#705: the course AGENTS.md holds the constitution (every AI tool loads it
    there), then the course's own section."""
    ok = step_12_generate_agents_md(course_root=tmp_path, is_subdir=True,
                                    mode="adopter", check_only=False)
    assert ok
    text = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert "## ⚠️ FERPA discipline" in text and "## Git & versioning" not in text
    assert "HERMES Learning" in text
    assert "<!-- canvas-toolbox:course-content -->" in text


# ---------------------------------------------------------------------------
# main() mode resolution — auto-detection must be authoritative by default
# (regression caught in code review, #345)
#
# Steps 10-12 now gate real writes on `mode` (fixing the is_subdir
# conflation bug — see step_10's docstring), but `mode` was still resolving
# to args.mode's old hardcoded default ("adopter") whenever no --mode flag
# was passed. Auto-detection was computed correctly; it just was never made
# authoritative. Running cb_init.py with no flags in canvas-toolbox's OWN
# checkout silently ran adopter steps (Canvas sync, course AGENTS.md, course
# .gitignore) against the toolkit's own repo.
# ---------------------------------------------------------------------------

def _run_cb_init_check(tmp_path, origin: str | None, extra: list[str] | None = None,
                       where: str = "GitHub/canvas-toolbox", beside: str = "other-project"):
    """Runs a copy of the toolkit's tools placed at tmp_path/<where>, a git repo
    with `origin`, so the mode comes from the copy's own folder and origin (#689:
    setup reads the toolkit's origin, not the cwd's)."""
    import shutil
    repo = tmp_path / where
    if beside:  # something else in the parent folder, as in a projects folder
        (repo.parent / beside).mkdir(parents=True)
    shutil.copytree(_TOOLS_DIR, repo / "lib" / "tools",
                    ignore=shutil.ignore_patterns("__pycache__", "target", "*_rs"))
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    if origin:
        subprocess.run(["git", "remote", "add", "origin", origin], cwd=repo, check=True)
    result = subprocess.run(
        [sys.executable, str(repo / "lib" / "tools" / "cb_init.py"), "--check",
         "--skip-playwright", "--yes", *(extra or [])],
        cwd=repo, capture_output=True, text=True, timeout=60,
    )
    return result.stdout + result.stderr


def test_no_mode_flag_in_maintainer_checkout_stays_maintainer(tmp_path):
    """The exact regression: no --mode flag, origin is chaz-clark/canvas-toolbox
    -> must resolve to maintainer and skip the adopter-only steps, not silently
    run Canvas sync / course AGENTS.md generation against the toolkit's own repo."""
    out = _run_cb_init_check(tmp_path, "https://github.com/chaz-clark/canvas-toolbox.git")
    assert "mode:      maintainer (auto-detected)" in out
    assert "Maintainer mode" in out
    assert "canvas-sync --pull" not in out.lower() or "would run" not in out.lower()


def test_no_mode_flag_in_adopter_checkout_stays_adopter(tmp_path):
    out = _run_cb_init_check(tmp_path, "https://github.com/smithu/ds250-master.git")
    assert "mode:      adopter (auto-detected)" in out


def test_no_mode_flag_with_the_toolkit_inside_a_course_folder_is_adopter(tmp_path):
    """#689: started from inside the toolkit clone, origin is the toolkit's repo,
    but a course folder is around it, so the course steps run."""
    out = _run_cb_init_check(tmp_path, "https://github.com/chaz-clark/canvas-toolbox.git",
                             where="itm327/canvas-toolbox", beside="")
    assert "mode:      adopter (auto-detected)" in out
    assert "Maintainer mode" not in out


def test_maintainer_mode_tells_the_agent_how_to_choose_a_course(tmp_path):
    out = _run_cb_init_check(tmp_path, "https://github.com/chaz-clark/canvas-toolbox.git")
    assert "mode:      maintainer (auto-detected)" in out
    assert "is the instructor's course folder, run setup again with --mode adopter" in out


def test_explicit_mode_flag_overrides_detection(tmp_path):
    """An explicit --mode still wins over auto-detection — e.g. testing
    adopter-facing behavior from a maintainer checkout on purpose."""
    out = _run_cb_init_check(
        tmp_path, "https://github.com/chaz-clark/canvas-toolbox.git",
        extra=["--mode", "adopter"],
    )
    assert "mode:      adopter (override — auto-detected: maintainer)" in out



# ---------------------------------------------------------------------------
# #685: after the token popup, setup carries on; #686: it asks for the course.
# ---------------------------------------------------------------------------

def _token_file(tmp_path, monkeypatch):
    """The popup's result: token + address in the token file, nothing in .env."""
    import _env_loader
    cfg = tmp_path / "home" / ".canvas" / "config"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("CANVAS_API_TOKEN=tok-fake\nCANVAS_BASE_URL=https://x.instructure.com\n")
    monkeypatch.setattr(_env_loader, "GLOBAL_CONFIG", cfg)
    monkeypatch.delenv("CANVAS_API_TOKEN", raising=False)
    monkeypatch.delenv("CANVAS_BASE_URL", raising=False)


def test_setup_writes_the_stub_then_carries_on_after_the_popup(
        tmp_path, monkeypatch, capsys):
    """#685: the issue's sequence: setup writes a blank .env and pauses, the popup
    saves the token to the token file, and the re-run carries on."""
    import _env_loader
    course = tmp_path / "course"
    course.mkdir()
    monkeypatch.chdir(course)
    monkeypatch.setattr(_env_loader, "GLOBAL_CONFIG", tmp_path / "no-token-file-yet")
    monkeypatch.delenv("CANVAS_API_TOKEN", raising=False)
    monkeypatch.delenv("CANVAS_BASE_URL", raising=False)
    assert cb_init.step_3_env_stub(course_root=course, auto_yes=True, check_only=False) is False
    assert (course / ".env").read_text() == cb_init.env_stub_content()
    _token_file(tmp_path, monkeypatch)        # the popup saved the token
    capsys.readouterr()
    assert cb_init.step_3_env_stub(course_root=course, auto_yes=True, check_only=False) is True
    assert "credentials resolve from" in capsys.readouterr().out


def test_step3_does_not_borrow_another_folders_env(tmp_path, monkeypatch, capsys):
    """Run from a folder whose .env is filled, this course's blank .env still stops."""
    import _env_loader
    course, other = tmp_path / "course", tmp_path / "other"
    course.mkdir(); other.mkdir()
    (course / ".env").write_text("CANVAS_API_TOKEN=\nCANVAS_BASE_URL=\n")
    (other / ".env").write_text("CANVAS_API_TOKEN=tok-other\n"
                                "CANVAS_BASE_URL=https://x.instructure.com\n"
                                "CANVAS_COURSE_ID=777\n")
    monkeypatch.chdir(other)
    monkeypatch.setattr(_env_loader, "GLOBAL_CONFIG", tmp_path / "nope")
    monkeypatch.delenv("CANVAS_API_TOKEN", raising=False)
    monkeypatch.delenv("CANVAS_BASE_URL", raising=False)
    monkeypatch.delenv("CANVAS_COURSE_ID", raising=False)
    assert cb_init.step_3_env_stub(course_root=course, auto_yes=True, check_only=False) is False
    assert not cb_init.course_id_known(course)


def test_a_course_id_only_in_the_environment_still_asks(tmp_path, monkeypatch):
    """#686: the course goes in this folder's .env, not just the shell."""
    monkeypatch.setenv("CANVAS_COURSE_ID", "777")
    assert not cb_init.course_id_known(tmp_path)


def test_step8_checks_the_token_from_the_token_file(tmp_path, monkeypatch):
    course = tmp_path / "course"
    course.mkdir()
    (course / ".env").write_text("CANVAS_API_TOKEN=\nCANVAS_BASE_URL=\n")
    monkeypatch.chdir(course)
    _token_file(tmp_path, monkeypatch)
    seen = {}

    def smoke(token, base_url):
        seen.update(token=token, base_url=base_url)
        return True, "ok"
    monkeypatch.setattr(cb_init, "smoke_test_canvas", smoke)
    assert cb_init.step_8_canvas_smoke(cwd=course, check_only=False)
    assert seen == {"token": "tok-fake", "base_url": "https://x.instructure.com"}


def test_the_pause_message_asks_which_course(capsys):
    cb_init._print_credential_next_step(Path("/nonexistent-course"))
    out = capsys.readouterr().out
    assert "Ask which Canvas course this folder is for" in out
    assert "CANVAS_COURSE_ID=<number>" in out
    assert "      4. Re-run cb-init yourself (keep --yes if the instructor already said yes)." in out


def test_the_pause_message_skips_the_course_when_it_is_set(tmp_path, capsys):
    (tmp_path / ".env").write_text("CANVAS_COURSE_ID=12345\n")
    cb_init._print_credential_next_step(tmp_path)
    out = capsys.readouterr().out
    assert "Ask which Canvas course" not in out
    assert "      3. Re-run cb-init yourself (keep --yes if the instructor already said yes)." in out


def test_step8_failure_with_the_token_file_says_enter_it_again(tmp_path, monkeypatch, capsys):
    course = tmp_path / "course"
    course.mkdir()
    (course / ".env").write_text("CANVAS_API_TOKEN=\nCANVAS_BASE_URL=\n")
    monkeypatch.chdir(course)
    _token_file(tmp_path, monkeypatch)
    monkeypatch.setattr(cb_init, "smoke_test_canvas", lambda t, u: (False, "HTTP 401"))
    assert cb_init.step_8_canvas_smoke(cwd=course, check_only=False) is False
    out = capsys.readouterr().out
    assert 'cb_enter_token.py" --popup' in out
    assert "Check CANVAS_API_TOKEN" not in out


def test_step11_asks_for_the_course_instead_of_failing(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("CANVAS_COURSE_ID", raising=False)
    ran = []
    monkeypatch.setattr(cb_init, "run_subprocess", lambda *a, **k: ran.append(a) or True)
    ok = step_11_canvas_sync(course_root=tmp_path, is_subdir=False,
                             mode="adopter", check_only=False)
    out = capsys.readouterr().out
    assert ok is False and ran == []
    assert "doesn't say which Canvas course it's for yet" in out
    assert "Re-run cb-init yourself" in out


def test_step11_check_only_says_what_it_would_do(tmp_path, monkeypatch, capsys):
    assert step_11_canvas_sync(course_root=tmp_path, is_subdir=False,
                               mode="adopter", check_only=True) is True
    out = capsys.readouterr().out
    assert "would ask which Canvas course" in out
    assert "Re-run cb-init" not in out


# ---------------------------------------------------------------------------
# #687: setup starts on a new computer (no uv yet), on Mac and on Windows.
# ---------------------------------------------------------------------------

BIN = Path(__file__).resolve().parents[2] / "bin"


def test_step1_on_windows_runs_the_official_installer(monkeypatch, capsys):
    ran = []
    monkeypatch.setattr(cb_init, "is_uv_installed", lambda: bool(ran))
    monkeypatch.setattr(cb_init.platform, "system", lambda: "Windows")
    monkeypatch.setattr(cb_init, "run_subprocess", lambda cmd, **k: ran.append(cmd) or True)
    assert cb_init.step_1_install_uv(auto_yes=True, check_only=False) is True
    assert ran[0][0] == "powershell" and "install.ps1" in ran[0][-1]
    assert "install manually" not in capsys.readouterr().out


def test_step1_failure_is_addressed_to_the_agent(monkeypatch, capsys):
    monkeypatch.setattr(cb_init, "is_uv_installed", lambda: False)
    monkeypatch.setattr(cb_init, "run_subprocess", lambda cmd, **k: False)
    assert cb_init.step_1_install_uv(auto_yes=True, check_only=False) is False
    assert "AGENT: the installer didn't finish. Run it yourself" in capsys.readouterr().out


def test_the_printed_installer_runs_as_is():
    """Quoting kept, so a shell given the line runs the whole pipe."""
    assert cb_init.uv_install_command_line("Darwin") == \
        "sh -c 'curl -LsSf https://astral.sh/uv/install.sh | sh'"
    assert cb_init.uv_install_command_line("Windows").endswith(
        '-Command "irm https://astral.sh/uv/install.ps1 | iex"')


def test_uv_install_command_per_computer():
    assert cb_init.uv_install_command("Darwin")[-1].endswith("install.sh | sh")
    assert cb_init.uv_install_command("Windows")[-1] == \
        "irm https://astral.sh/uv/install.ps1 | iex"


@pytest.mark.skipif(sys.platform == "win32", reason="Mac/Linux setup script")
def test_setup_finds_uv_in_its_install_folder_when_not_on_path(tmp_path):
    """A just-installed uv sits in ~/.local/bin, which this shell's PATH may lack."""
    home = tmp_path / "home"
    fake = home / ".local" / "bin" / "uv"
    fake.parent.mkdir(parents=True)
    fake.write_text('#!/bin/sh\necho "FAKE-UV $*"\necho "PATH=$PATH"\n')
    fake.chmod(0o755)
    r = subprocess.run(["/bin/bash", str(BIN / "cb-init"), "--check"],
                       env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("FAKE-UV run --project ")
    first, path = r.stdout.splitlines()[:2]
    assert first.endswith("lib/tools/cb_init.py --check")
    assert path.startswith(f"PATH={fake.parent}:")   # setup's own uv calls find it
    assert "installing it" not in r.stdout


def test_windows_setup_installs_uv_then_runs_setup():
    text = (BIN / "cb-init.cmd").read_text()
    assert "irm https://astral.sh/uv/install.ps1 | iex" in text
    assert "-ExecutionPolicy ByPass" in text
    assert r'lib\tools\cb_init.py" %*' in text
    assert 'set "PATH=%USERPROFILE%\\.local\\bin;' in text


# ---------------------------------------------------------------------------
# #688: a question no one can answer stops setup with a message for the agent.
# ---------------------------------------------------------------------------

class _Stdin:
    def __init__(self, tty):
        self._tty = tty

    def isatty(self):
        return self._tty


def test_a_question_no_one_can_answer_stops_setup(monkeypatch, capsys):
    monkeypatch.setattr(cb_init.sys, "stdin", _Stdin(False))
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("asked anyway"))
    with pytest.raises(cb_init.NoOneToAnswer):
        cb_init.prompt_y_n("Step 6/14: install the browser?")
    assert "Step 6/14: install the browser?" in capsys.readouterr().out


def test_yes_still_answers_without_anyone_there(monkeypatch):
    monkeypatch.setattr(cb_init.sys, "stdin", _Stdin(False))
    assert cb_init.prompt_y_n("Step 2/14: install Python?", auto_yes=True) is True


def test_someone_at_the_keyboard_is_still_asked(monkeypatch):
    monkeypatch.setattr(cb_init.sys, "stdin", _Stdin(True))
    monkeypatch.setattr("builtins.input", lambda *a: "n")
    assert cb_init.prompt_y_n("Step 2/14: install Python?") is False


def test_setup_stops_at_the_question_and_tells_the_agent(monkeypatch, capsys):
    monkeypatch.setattr(cb_init.sys, "stdin", _Stdin(False))
    monkeypatch.setattr(cb_init.sys, "argv", ["cb_init.py", "--mode", "adopter"])
    monkeypatch.setattr(cb_init, "step_1_install_uv", lambda **k: True)
    monkeypatch.setattr(cb_init, "step_2_install_python",
                        lambda **k: cb_init.prompt_y_n("Step 2/14: install Python 3.14?"))
    monkeypatch.setattr(cb_init, "step_3_env_stub", lambda **k: pytest.fail("ran on"))
    assert cb_init.main() == 1
    out = capsys.readouterr().out
    assert "Step 2/14: install Python 3.14?" in out
    assert "FOR THE AGENT, NOT THE INSTRUCTOR" in out
    assert "Run setup again with --check" in out
    assert "On their yes, run setup again with --yes." in out
    assert "Skipped" not in out


# ---------------------------------------------------------------------------
# #689: a course folder gets instructor (adopter) mode however setup started.
# ---------------------------------------------------------------------------

TOOLKIT_ORIGIN = "https://github.com/chaz-clark/canvas-toolbox.git"


def test_a_fresh_course_folder_holding_only_the_toolkit_is_a_course(tmp_path):
    (tmp_path / "itm327" / "canvas-toolbox").mkdir(parents=True)
    (tmp_path / "itm327" / ".vscode").mkdir()
    assert cb_init.course_folder_around(tmp_path / "itm327" / "canvas-toolbox")


def test_a_folder_setup_has_been_in_is_a_course(tmp_path):
    course = tmp_path / "itm327"
    (course / "canvas-toolbox").mkdir(parents=True)
    (course / "syllabus.pdf").write_text("fake")
    (course / ".env").write_text("CANVAS_COURSE_ID=12345\n")
    assert cb_init.course_folder_around(course / "canvas-toolbox")


def test_a_home_or_projects_folder_is_not_a_course(tmp_path):
    (tmp_path / "work" / "canvas-toolbox").mkdir(parents=True)
    (tmp_path / "work" / "other-project").mkdir()
    assert not cb_init.course_folder_around(tmp_path / "work" / "canvas-toolbox")


def test_mode_follows_the_course_folder_then_the_origin():
    assert cb_init.detect_mode(TOOLKIT_ORIGIN, Path("x"), course_around=True) == "adopter"
    assert cb_init.detect_mode(TOOLKIT_ORIGIN, Path("x"), course_around=False) == "maintainer"
    assert cb_init.detect_mode("https://example.com/x.git", Path("x"),
                               course_around=False) == "adopter"


def test_mode_reads_the_toolkits_origin_not_the_cwds(tmp_path, monkeypatch):
    """Started from a folder with another origin, the toolkit's own origin counts."""
    sp = subprocess
    repo = tmp_path / "canvas-toolbox"
    sp.run(["git", "init", "-q", str(repo)], check=True)
    sp.run(["git", "-C", str(repo), "remote", "add", "origin", TOOLKIT_ORIGIN], check=True)
    other = tmp_path / "elsewhere"
    sp.run(["git", "init", "-q", str(other)], check=True)
    sp.run(["git", "-C", str(other), "remote", "add", "origin", "https://example.com/x.git"],
           check=True)
    monkeypatch.chdir(other)
    assert cb_init.get_git_remote_origin(repo) == TOOLKIT_ORIGIN
    assert cb_init.get_git_remote_origin() == "https://example.com/x.git"


def test_step10_fills_in_a_gitignore_holding_only_env(tmp_path):
    """#693: step 3 creates .gitignore with just `.env` before writing the .env;
    step 10 must still write the course's lines, not skip."""
    (tmp_path / ".gitignore").write_text(".env\n")
    assert step_10_gitignore(course_root=tmp_path, is_subdir=True, mode="adopter",
                             check_only=False)
    lines = (tmp_path / ".gitignore").read_text().split()
    assert {".env", "canvas-toolbox/", "canvas-copy/", "handoffs/", ".canvas/"} <= set(lines)


def test_step10_leaves_a_courses_own_gitignore_alone(tmp_path):
    (tmp_path / ".gitignore").write_text(".env\nnotes/\n")
    step_10_gitignore(course_root=tmp_path, is_subdir=True, mode="adopter", check_only=False)
    assert (tmp_path / ".gitignore").read_text() == ".env\nnotes/\n"


def test_instructor_setup_skips_the_toolkit_developer_steps(monkeypatch, capsys):
    """#692: no commit checks and no 300 MB browser for an instructor at setup."""
    monkeypatch.setattr(cb_init, "is_pre_commit_installed", lambda: pytest.fail("checked"))
    monkeypatch.setattr(cb_init, "is_playwright_chromium_installed",
                        lambda: pytest.fail("checked"))
    assert cb_init.step_7_pre_commit(auto_yes=False, check_only=False, mode="adopter")
    assert cb_init.step_6_playwright(auto_yes=False, check_only=False, skip=False,
                                     mode="adopter")
    out = capsys.readouterr().out
    assert "commit checks are for changing the toolkit" in out
    assert "downloaded the first time a task needs it" in out


def test_maintainer_setup_still_offers_the_developer_steps(monkeypatch, capsys):
    monkeypatch.setattr(cb_init, "is_pre_commit_installed", lambda: True)
    monkeypatch.setattr(cb_init, "is_playwright_chromium_installed", lambda: True)
    assert cb_init.step_7_pre_commit(auto_yes=False, check_only=False, mode="maintainer")
    assert cb_init.step_6_playwright(auto_yes=False, check_only=False, skip=False,
                                     mode="maintainer")
    assert "skipped" not in capsys.readouterr().out


def test_rust_step_text_is_current(capsys):
    cb_init.step_5_rust_optional(check_only=False, with_rust=False)
    out = capsys.readouterr().out
    assert "v1.5" not in out and "v2.x" not in out


@pytest.mark.parametrize("mode,cmd", [("adopter", ["uv", "sync"]),
                                      ("maintainer", ["uv", "sync", "--group", "dev"])])
def test_step4_installs_developer_tools_only_for_the_toolkits_own_copy(monkeypatch, mode, cmd):
    """#692: pyproject's default-groups = [] keeps pytest/ruff/pre-commit out of a
    course; maintainer setup asks for them."""
    ran = []
    monkeypatch.setattr(cb_init, "is_uv_synced", lambda: True)
    monkeypatch.setattr(cb_init, "run_subprocess", lambda c, **kw: ran.append(c) or True)
    assert cb_init.step_4_uv_sync(auto_yes=False, check_only=False, mode=mode)
    assert ran == [cmd]


def test_pyproject_leaves_the_dev_group_out_by_default():
    import tomllib
    toml = tomllib.loads((Path(__file__).resolve().parents[2] / "pyproject.toml").read_text())
    assert toml["tool"]["uv"]["default-groups"] == []
