"""Unit + integration tests — the pre-push FERPA guard (#285).

The agent-layer guardian can't see `git push`, and a push cannot be undone. These
pin the two things that matter: it BLOCKS Zone-2 data reaching a remote, and it does
not get in the way of ordinary work (a guard that cries wolf gets `--no-verify`'d).

The end-to-end tests drive the real hook process in a real git repo, because the
range logic is where this can silently do nothing — a pattern-only assertion is what
let #277 ship.
"""
import io
import subprocess
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import ferpa_pre_push  # noqa: E402
from ferpa_pre_push import (  # noqa: E402
    _UID_NAME_MAP,
    _dirs_of,
    ensure_pre_push_hook,
    format_block,
    github_repo,
    match_paths,
    parse_push_specs,
    range_args,
)
from grade_guardian import compile_zone2, load_zone2  # noqa: E402

HOOK = _TOOLS_DIR / "ferpa_pre_push.py"
_NULL = "0" * 40


def _git(repo, *args, **kw):
    return subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True, **kw)


def _repo(tmp_path):
    """A real git repo with an origin it can push to (a bare remote)."""
    bare = tmp_path / "origin.git"
    _git(tmp_path, "init", "--bare", "-q", str(bare))
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", ".")
    _git(work, "config", "user.email", "t@t.t")
    _git(work, "config", "user.name", "T")
    _git(work, "remote", "add", "origin", str(bare))
    (work / "README.md").write_text("hi\n", encoding="utf-8")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "init")
    return work


# --- stdin parsing + range resolution ---------------------------------------

def test_parse_push_specs_skips_a_branch_deletion():
    """A deletion publishes nothing — blocking it would be pure obstruction."""
    text = (f"refs/heads/x {_NULL} refs/heads/x abc123\n"
            f"refs/heads/y def456 refs/heads/y {_NULL}\n")
    assert parse_push_specs(text) == [("def456", _NULL)]


def test_parse_push_specs_ignores_malformed_lines():
    assert parse_push_specs("garbage\n\n") == []


def test_range_args_handles_a_new_branch():
    """The case a naive `remote..local` gets wrong. With no base, exclude what the
    remote being pushed to already has (#587: not what ANY remote has — a new empty
    remote receives commits that only origin had)."""
    assert range_args("abc", _NULL, "b") == ["abc", "--not", "--remotes=b"]
    assert range_args("abc", _NULL) == ["abc", "--not", "--remotes"]
    assert range_args("abc", "def", "b") == ["def..abc"]


# --- path matching -----------------------------------------------------------

def test_match_paths_uses_the_shared_zone2_list(tmp_path):
    """One pattern source, not two. A second list would drift — the bug 1.16.0 fixed
    a layer down after the guardian's own two regexes had already diverged."""
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "ferpa_zone2.txt").write_text(r"_all_posts\.md" "\n",
                                                          encoding="utf-8")
    path_re, _ = compile_zone2(load_zone2(tmp_path)[0])
    hits = match_paths(
        ["README.md", "grading/.deid_master.csv", "discussions/m3/_all_posts.md"],
        path_re)
    assert hits == ["grading/.deid_master.csv", "discussions/m3/_all_posts.md"]


def test_uid_name_map_pattern_catches_serializations_but_not_prose():
    for carrier in ('{"806485": "Jane Doe"}', "806485 = 'Jane Doe'",
                    '900005,"Dot, Dana"'):
        assert _UID_NAME_MAP.search(carrier), carrier
    for benign in ("version = '1.18.0'", "see RFC 2119", "{'count': 42}"):
        assert not _UID_NAME_MAP.search(benign), benign


# --- output never leaks a filename ------------------------------------------

def test_output_withholds_leaf_filenames():
    """A matched FILENAME may itself be a student name. Directories only — the whole
    point of the guard is undone if the denial prints what it caught."""
    hits = ["grading/kc3/submissions_raw/Lastname_Firstname_9912.docx"]
    assert _dirs_of(hits) == ["grading/kc3/submissions_raw/"]
    msg = format_block(hits, [], scanned_content=True)
    assert "Lastname" not in msg and "Firstname" not in msg
    assert "grading/kc3/submissions_raw/" in msg


def test_block_message_leads_with_the_non_destructive_fix():
    """A blocked push lands on someone trying to share their work, and 'rewrite
    history' is beyond most faculty. A message that only says what's wrong produces
    --no-verify."""
    msg = format_block(["grading/.deid_master.csv"], [], scanned_content=True)
    assert msg.index("git switch -c clean-work") < msg.index("filter-repo")
    assert "--no-verify" in msg and "cannot be undone" in msg
    assert "FALSE POSITIVE" in msg          # and how to narrow it


def test_block_message_says_when_content_scanning_is_off():
    """Never silently degrade — a guard that quietly does less is the same false
    confidence #278 was filed about."""
    off = format_block(["grading/.deid_master.csv"], [], scanned_content=False)
    assert "content scanning is OFF" in off
    on = format_block(["grading/.deid_master.csv"], [], scanned_content=True)
    assert "content scanning is OFF" not in on


# --- installer ---------------------------------------------------------------

def test_installs_to_git_hooks_not_hookspath(tmp_path):
    """NOT core.hooksPath: git consults that INSTEAD OF .git/hooks/, so setting it
    silently disables an existing .git/hooks/pre-commit — and `pre-commit install`
    then refuses to run. That would recreate the very failure #278 was about."""
    repo = _repo(tmp_path)
    assert ensure_pre_push_hook(repo, "canvas-toolbox", apply=False) == "would-install"
    assert not (repo / ".git" / "hooks" / "pre-push").exists()
    assert ensure_pre_push_hook(repo, "canvas-toolbox", apply=True) == "installed"
    hook = repo / ".git" / "hooks" / "pre-push"
    assert hook.is_file() and hook.stat().st_mode & 0o111       # executable
    assert ensure_pre_push_hook(repo, "canvas-toolbox", apply=True) == "present"
    assert _git(repo, "config", "--get", "core.hooksPath").stdout.strip() == ""


def test_pre_commit_framework_hook_survives_install(tmp_path):
    """The concrete regression: canvas-toolbox itself drives ruff/actionlint through
    the pre-commit framework at .git/hooks/pre-commit. Installing must not touch it."""
    repo = _repo(tmp_path)
    pc = repo / ".git" / "hooks" / "pre-commit"
    pc.write_text("#!/bin/sh\n# pre-commit framework\nexit 0\n", encoding="utf-8")
    ensure_pre_push_hook(repo, "canvas-toolbox", apply=True)
    assert "pre-commit framework" in pc.read_text(encoding="utf-8")


def test_never_clobbers_a_foreign_pre_push_hook(tmp_path):
    repo = _repo(tmp_path)
    hook = repo / ".git" / "hooks" / "pre-push"
    hook.write_text("#!/bin/sh\necho theirs\n", encoding="utf-8")
    assert ensure_pre_push_hook(repo, "canvas-toolbox", apply=True) == "skip-foreign"
    assert "theirs" in hook.read_text(encoding="utf-8")


def test_reports_no_git_outside_a_repo(tmp_path):
    assert ensure_pre_push_hook(tmp_path, "canvas-toolbox", apply=True) == "no-git"


# --- end to end, through the real hook process -------------------------------

def _run_hook(repo, local_sha, remote_sha, remote="origin"):
    """Git runs the hook as `pre-push <remote name> <url>`."""
    return subprocess.run(
        [sys.executable, str(HOOK), remote, f"/remotes/{remote}"], cwd=str(repo),
        text=True, capture_output=True,
        input=f"refs/heads/main {local_sha} refs/heads/main {remote_sha}\n")


def test_clean_history_passes(tmp_path):
    repo = _repo(tmp_path)
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    r = _run_hook(repo, sha, _NULL)
    assert r.returncode == 0, r.stderr


def test_a_zone2_file_in_the_range_blocks(tmp_path):
    repo = _repo(tmp_path)
    (repo / "grading").mkdir()
    (repo / "grading" / ".deid_master.csv").write_text(
        "deid_code,user_id\nS-A,1\n", encoding="utf-8")
    _git(repo, "add", "-f", "grading/.deid_master.csv")
    _git(repo, "commit", "-qm", "oops")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    r = _run_hook(repo, sha, _NULL)
    assert r.returncode == 1
    assert "PUSH BLOCKED" in r.stderr
    assert "grading/" in r.stderr


def test_deleting_the_file_later_still_blocks(tmp_path):
    """History is what gets published. A later commit removing the file does not
    unpublish it — checking the worktree instead of the range would miss this."""
    repo = _repo(tmp_path)
    (repo / "grading").mkdir()
    (repo / "grading" / ".keymap.json").write_text("{}", encoding="utf-8")
    _git(repo, "add", "-f", "grading/.keymap.json")
    _git(repo, "commit", "-qm", "add")
    _git(repo, "rm", "-q", "grading/.keymap.json")
    _git(repo, "commit", "-qm", "remove")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    r = _run_hook(repo, sha, _NULL)
    assert r.returncode == 1, "worktree is clean but history still carries it"


_KEYMAP = "".join(
    f'"K-{i:04d}": {{"file": "submission_{i}.txt", "user_id": {900000 + i}}},\n'
    for i in range(1, 9))
_KEYMAP = "{\n" + _KEYMAP + "}\n"


def _published_keymap(tmp_path):
    """A repo whose origin already has grading/.keymap.json (committed by mistake
    and pushed before the hook existed). Returns (repo, sha already on origin)."""
    repo = _repo(tmp_path)
    (repo / "grading").mkdir()
    (repo / "grading" / ".keymap.json").write_text(_KEYMAP, encoding="utf-8")
    _git(repo, "add", "-f", "grading/.keymap.json")
    _git(repo, "commit", "-qm", "committed by mistake")
    first = _git(repo, "rev-parse", "HEAD").stdout.strip()
    _git(repo, "push", "-q", "origin", "HEAD:refs/heads/main")
    return repo, first


def test_removing_an_already_published_file_from_tracking_passes(tmp_path):
    """#587: the safe fix (untrack the file, ignore it) sends no protected content,
    only the deletion and the .gitignore. Blocking it left --no-verify as the only
    way through."""
    repo, first = _published_keymap(tmp_path)
    _git(repo, "rm", "-q", "--cached", "grading/.keymap.json")
    (repo / ".gitignore").write_text("grading/.keymap.json\n", encoding="utf-8")
    _git(repo, "add", ".gitignore")
    _git(repo, "commit", "-qm", "stop tracking the keymap")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    r = _run_hook(repo, sha, first)
    assert r.returncode == 0, r.stderr
    assert "history" in r.stderr  # says the file stays in what was already pushed


def _untracked(repo):
    _git(repo, "rm", "-q", "--cached", "grading/.keymap.json")
    (repo / ".gitignore").write_text("grading/.keymap.json\n", encoding="utf-8")
    _git(repo, "add", ".gitignore")
    _git(repo, "commit", "-qm", "stop tracking the keymap")
    return _git(repo, "rev-parse", "HEAD").stdout.strip()


def test_untracking_then_pushing_to_a_new_remote_still_blocks(tmp_path):
    """Review of #587: a new, empty remote receives the commit that added the file,
    even though origin already had it. Only what THIS remote has is excluded."""
    repo, _ = _published_keymap(tmp_path)
    sha = _untracked(repo)
    _git(tmp_path, "init", "--bare", "-q", str(tmp_path / "b.git"))
    _git(repo, "remote", "add", "b", str(tmp_path / "b.git"))
    r = _run_hook(repo, sha, _NULL, remote="b")
    assert r.returncode == 1 and "PUSH BLOCKED" in r.stderr


def test_untracking_passes_with_the_content_scan_on(tmp_path):
    repo, first = _published_keymap(tmp_path)
    (repo / ".claude").mkdir()
    (repo / ".claude" / "ferpa_scan_content").write_text("", encoding="utf-8")
    sha = _untracked(repo)
    r = _run_hook(repo, sha, first)
    assert r.returncode == 0, r.stderr


def test_a_local_only_file_moved_to_an_unprotected_path_blocks(tmp_path):
    """Review of #587: a rename with new content reads as a delete plus an add; the
    content goes out under a name no pattern matches."""
    repo, first = _published_keymap(tmp_path)
    _git(repo, "mv", "grading/.keymap.json", "notes.json")
    (repo / "notes.json").write_text(_KEYMAP.replace("}\n", '"note": 1}\n'), encoding="utf-8")
    _git(repo, "commit", "-qam", "moved")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    r = _run_hook(repo, sha, first)
    assert r.returncode == 1 and "PUSH BLOCKED" in r.stderr


def test_a_plain_rename_of_a_local_only_file_blocks(tmp_path):
    repo, first = _published_keymap(tmp_path)
    _git(repo, "mv", "grading/.keymap.json", "keymap-copy.json")
    _git(repo, "commit", "-qm", "renamed")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    r = _run_hook(repo, sha, first)
    assert r.returncode == 1


def test_changing_an_already_published_file_still_blocks(tmp_path):
    repo, first = _published_keymap(tmp_path)
    (repo / "grading" / ".keymap.json").write_text('{"S-A": "file.docx"}', encoding="utf-8")
    _git(repo, "commit", "-qam", "updated keymap")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    r = _run_hook(repo, sha, first)
    assert r.returncode == 1 and "PUSH BLOCKED" in r.stderr


def test_course_local_pattern_blocks_through_the_real_hook(tmp_path):
    """The Brightspace case end-to-end: a consumer's own name-bearing file, at a
    path no shipped pattern knows, blocked because the git layer reads the same
    .claude/ferpa_zone2.txt the agent layer does."""
    repo = _repo(tmp_path)
    (repo / ".claude").mkdir()
    (repo / ".claude" / "ferpa_zone2.txt").write_text(r"_all_posts\.md" "\n",
                                                      encoding="utf-8")
    (repo / "discussions").mkdir()
    (repo / "discussions" / "_all_posts.md").write_text("post\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "posts")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    r = _run_hook(repo, sha, _NULL)
    assert r.returncode == 1
    assert "discussions/" in r.stderr
    assert "_all_posts.md" not in r.stderr        # leaf withheld even here


def test_content_scan_is_off_by_default_and_catches_when_enabled(tmp_path):
    """A uid->name map at an unremarkable path: invisible to path checks, which is
    exactly why the scan exists. Opt-in because surname scanning false-positives."""
    repo = _repo(tmp_path)
    (repo / "notes.md").write_text('{"806485": "Jane Doe"}\n', encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "notes")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()

    assert _run_hook(repo, sha, _NULL).returncode == 0        # default: path only
    (repo / ".claude").mkdir(exist_ok=True)
    (repo / ".claude" / "ferpa_scan_content").write_text("", encoding="utf-8")
    r = _run_hook(repo, sha, _NULL)
    assert r.returncode == 1 and "CONTENT" in r.stderr
    assert "Jane" not in r.stderr                             # never echoes the name


def test_fails_open_on_unparseable_stdin(tmp_path):
    """A guardrail must never brick a repo."""
    repo = _repo(tmp_path)
    r = subprocess.run([sys.executable, str(HOOK)], cwd=str(repo), text=True,
                       capture_output=True, input="not a push spec\n")
    assert r.returncode == 0


def test_installed_hook_actually_runs_on_a_real_push(tmp_path):
    """The whole point. Install it the way cb_update does, then run a real
    `git push` and assert git refuses."""
    repo = _repo(tmp_path)
    toolkit = repo / "canvas-toolbox" / "lib" / "tools"
    toolkit.mkdir(parents=True)
    for mod in ("ferpa_pre_push.py", "grade_guardian.py"):
        (toolkit / mod).write_text((_TOOLS_DIR / mod).read_text(encoding="utf-8"),
                                   encoding="utf-8")
    ensure_pre_push_hook(repo, "canvas-toolbox", apply=True)
    (repo / "grading").mkdir()
    (repo / "grading" / ".known_names.txt").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "-f", "grading/.known_names.txt", "canvas-toolbox")
    _git(repo, "commit", "-qm", "leak")

    r = _git(repo, "push", "origin", "HEAD:refs/heads/main")
    assert r.returncode != 0, "git push should have been refused"
    assert "PUSH BLOCKED" in (r.stdout + r.stderr)


def test_hook_skips_a_python3_that_cannot_run(tmp_path):
    """#467: on Windows `python3` is often the Microsoft Store stub. The hook
    must find a Python that runs and still refuse the push for the RIGHT reason,
    not with the stub's install prompt."""
    import os
    repo = _repo(tmp_path)
    toolkit = repo / "canvas-toolbox" / "lib" / "tools"
    toolkit.mkdir(parents=True)
    for mod in ("ferpa_pre_push.py", "grade_guardian.py"):
        (toolkit / mod).write_text((_TOOLS_DIR / mod).read_text(encoding="utf-8"),
                                   encoding="utf-8")
    ensure_pre_push_hook(repo, "canvas-toolbox", apply=True)
    (repo / "grading").mkdir()
    (repo / "grading" / ".known_names.txt").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "-f", "grading/.known_names.txt", "canvas-toolbox")
    _git(repo, "commit", "-qm", "leak")

    b = tmp_path / "bin"
    b.mkdir()
    stub = b / "python3"
    stub.write_text("#!/bin/sh\necho 'Python was not found; run without arguments "
                    "to install from the Microsoft Store' >&2\nexit 49\n")
    stub.chmod(0o755)
    (b / "python").symlink_to(sys.executable)
    env = {**os.environ, "PATH": f"{b}{os.pathsep}{os.environ['PATH']}"}

    r = _git(repo, "push", "origin", "HEAD:refs/heads/main", env=env)
    assert r.returncode != 0, "git push should have been refused"
    assert "PUSH BLOCKED" in (r.stdout + r.stderr)


# --- the GUI rendering contract (genchi genbutsu, then jidoka) ---------------
#
# Verified by reading VS Code's git extension (dist/main.js) and running a real
# blocked push. Its error path is, verbatim:
#
#   b = (stderr || stdout || message).replace(/^error: /mi,"")
#         .split(/[\r\n]/).filter(s => !!s)
#   msg = stdout ? b[b.length-1] : b[0]
#   showErrorMessage(msg, {modal: true}, "Open Git Log", "Show Command Output")
#
# So a faculty member pushing from VS Code gets a MODAL dialog containing ONE line
# of ours — and the full text only behind a button. Two properties make that line
# the right one, and both are silent to break. These are the andon cord.

def _vscode_modal_line(stderr: str, stdout: str) -> str:
    """Port of the algorithm above. If VS Code changes, this test is where we find
    out — better here than in front of an instructor."""
    import re
    b = re.sub(r"^error: ", "", stderr, flags=re.I | re.M)
    lines = [s for s in re.split(r"[\r\n]", b) if s]
    if not lines:
        return "Git error"
    return lines[-1] if stdout else lines[0]


def test_vscode_modal_states_the_actual_reason(tmp_path):
    """PROPERTY 1: the first non-empty stderr line must stand alone. VS Code shows
    b[0] and hides the rest behind 'Show Command Output'. Add a preamble to stderr
    and the instructor's modal reads that instead — which is how a carefully written
    denial becomes an unexplained wall."""
    repo = _repo(tmp_path)
    (repo / "grading").mkdir()
    (repo / "grading" / ".deid_master.csv").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "-f", "grading/.deid_master.csv")
    _git(repo, "commit", "-qm", "leak")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    r = _run_hook(repo, sha, _NULL)

    modal = _vscode_modal_line(r.stderr, r.stdout)
    assert "PUSH BLOCKED" in modal and "FERPA" in modal, modal
    assert "GIT PUSH BLOCKED" in modal, modal      # #483: says it is git, not a Canvas write
    assert "failed to push" not in modal


def test_hook_writes_nothing_to_stdout(tmp_path):
    """PROPERTY 2: VS Code switches to the LAST line when stdout is non-empty — and
    git appends its own 'error: failed to push some refs' last. So a single stray
    print() to stdout silently replaces the whole denial with git's generic message.
    Everything this hook says must go to stderr."""
    repo = _repo(tmp_path)
    (repo / "grading").mkdir()
    (repo / "grading" / ".keymap.json").write_text("{}", encoding="utf-8")
    _git(repo, "add", "-f", "grading/.keymap.json")
    _git(repo, "commit", "-qm", "leak")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    r = _run_hook(repo, sha, _NULL)
    assert r.stdout == "", f"stdout must stay empty; got {r.stdout!r}"


def test_a_committed_credential_file_blocks_the_push(tmp_path):
    """A pushed token is worse than a pushed name in one specific way: it's usable
    by anyone who finds it, with no institutional relationship required, and
    revocation is the only remedy. .env is gitignored today — but #285 exists
    because an ignore restructure quietly stopped covering three paths."""
    repo = _repo(tmp_path)
    (repo / ".env").write_text("CANVAS_API_TOKEN=10706~secret\n", encoding="utf-8")
    _git(repo, "add", "-f", ".env")
    _git(repo, "commit", "-qm", "oops")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    r = _run_hook(repo, sha, _NULL)
    assert r.returncode == 1, r.stderr
    assert "PUSH BLOCKED" in r.stderr
    assert "secret" not in r.stderr          # never echoes what it caught


def test_an_env_template_does_not_block_the_push(tmp_path):
    """Repos track .env.example on purpose. Blocking it would train people to
    --no-verify, which costs more than it protects."""
    repo = _repo(tmp_path)
    (repo / ".env.example").write_text("CANVAS_API_TOKEN=\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "template")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    assert _run_hook(repo, sha, _NULL).returncode == 0


def test_installed_hook_tells_the_remotes_apart_on_a_real_push(tmp_path):
    """Review of #587: git passes the remote's name to the hook; the installed
    script must hand it on, or a new remote is checked as if it were origin."""
    repo, _ = _published_keymap(tmp_path)
    toolkit = repo / "canvas-toolbox" / "lib" / "tools"
    toolkit.mkdir(parents=True)
    for mod in ("ferpa_pre_push.py", "grade_guardian.py"):
        (toolkit / mod).write_text((_TOOLS_DIR / mod).read_text(encoding="utf-8"),
                                   encoding="utf-8")
    (repo / ".git" / "info" / "exclude").write_text("canvas-toolbox/\n", encoding="utf-8")
    ensure_pre_push_hook(repo, "canvas-toolbox", apply=True)
    _untracked(repo)

    ok = _git(repo, "push", "origin", "HEAD:refs/heads/main")
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "history" in ok.stderr

    _git(tmp_path, "init", "--bare", "-q", str(tmp_path / "b.git"))
    _git(repo, "remote", "add", "b", str(tmp_path / "b.git"))
    r = _git(repo, "push", "b", "HEAD:refs/heads/main")
    assert r.returncode != 0, "a new remote would receive the file's first commit"
    assert "PUSH BLOCKED" in (r.stdout + r.stderr)


# --- a private folder's history never goes to a public repo -----------------

def _destination(tmp_path, monkeypatch, remotes, public, url, sha="a" * 40):
    """main() as git calls it, with GitHub's answers made up. Returns (exit code, asked)."""
    repo = tmp_path / "course"
    repo.mkdir()
    _git(repo, "init", "-q", ".")
    for name, address in remotes.items():
        _git(repo, "remote", "add", name, address)
    asked = []

    def answer(name, timeout):
        asked.append(name)
        return public[name]
    monkeypatch.setattr(ferpa_pre_push, "is_public", answer)
    monkeypatch.setattr(sys, "argv", ["pre-push", "site", url])
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"refs/heads/x {sha} refs/heads/x {_NULL}\n"))
    monkeypatch.chdir(repo)
    return ferpa_pre_push.main(), asked


_SITE = "git@github.com:org/course-site.git"
_TWO = {"site": _SITE, "origin": "https://github.com/prof/course-master.git"}


@pytest.mark.parametrize("url", [
    "https://github.com/Prof/Course.git", "https://github.com/prof/course",
    "https://token@github.com/prof/course.git", "git@github.com:prof/course.git",
    "ssh://git@github.com/prof/course.git", "ssh://git@github.com:22/prof/course/",
    "ssh://git@ssh.github.com:443/prof/course.git",
])
def test_github_repo_reads_every_address_form(url):
    assert github_repo(url) == "prof/course"


@pytest.mark.parametrize("url", [
    "/tmp/b.git", "https://gitlab.com/prof/course.git", "https://notgithub.com/prof/course",
    "https://example.com/github.com/prof/course", "DISABLED", ""])
def test_github_repo_ignores_other_addresses(url):
    assert github_repo(url) is None


def test_a_private_folder_pushed_to_a_public_repo_blocks(tmp_path, monkeypatch, capsys):
    code, _ = _destination(tmp_path, monkeypatch, _TWO,
                           {"org/course-site": True, "prof/course-master": False}, _SITE)
    err = capsys.readouterr().err
    assert code == 1
    assert "GIT PUSH BLOCKED" in err and "org/course-site" in err
    assert "git push origin <your-branch>" in err


def test_a_full_address_with_no_remote_name_blocks_too(tmp_path, monkeypatch):
    code, _ = _destination(tmp_path, monkeypatch, {"origin": _TWO["origin"]},
                           {"org/course-site": True, "prof/course-master": False}, _SITE)
    assert code == 1


def test_a_push_to_the_private_repo_passes(tmp_path, monkeypatch, capsys):
    code, _ = _destination(tmp_path, monkeypatch, _TWO,
                           {"org/course-site": True, "prof/course-master": False},
                           _TWO["origin"])
    assert (code, capsys.readouterr().err) == (0, "")


def test_public_repos_only_passes(tmp_path, monkeypatch, capsys):
    """A public fork and its public upstream: nothing private to protect."""
    code, _ = _destination(tmp_path, monkeypatch, _TWO,
                           {"org/course-site": True, "prof/course-master": True}, _SITE)
    assert (code, capsys.readouterr().err) == (0, "")


def test_one_remote_is_never_looked_up(tmp_path, monkeypatch):
    code, asked = _destination(tmp_path, monkeypatch, {"site": _SITE}, {}, _SITE)
    assert (code, asked) == (0, [])


def test_deleting_a_public_branch_passes(tmp_path, monkeypatch):
    """Taking a branch back down must stay possible."""
    code, asked = _destination(tmp_path, monkeypatch, _TWO, {}, _SITE, sha=_NULL)
    assert (code, asked) == (0, [])


@pytest.mark.parametrize("public", [
    {"org/course-site": None}, {"org/course-site": True, "prof/course-master": None}])
def test_an_unanswered_lookup_passes_and_says_so(tmp_path, monkeypatch, capsys, public):
    code, _ = _destination(tmp_path, monkeypatch, _TWO, public, _SITE)
    assert code == 0
    assert "couldn't check" in capsys.readouterr().err


@pytest.mark.parametrize("returncode, stderr, expected", [
    (0, "", True),
    (128, "fatal: could not read Username for 'https://github.com'", False),
    (128, "fatal: unable to access: Could not resolve host: github.com", None)])
def test_is_public_reads_gits_answer_signed_out(monkeypatch, returncode, stderr, expected):
    seen = {}

    def run(cmd, **kw):
        seen.update(kw, cmd=cmd)
        return subprocess.CompletedProcess(cmd, returncode, "", stderr)
    monkeypatch.setenv("GIT_DIR", "/somewhere/.git")
    monkeypatch.setattr(ferpa_pre_push.subprocess, "run", run)
    assert ferpa_pre_push.is_public("prof/course", 5) is expected
    assert "credential.helper=" in seen["cmd"]
    assert "GIT_DIR" not in seen["env"]
    assert seen["env"]["HOME"] == seen["cwd"]


def test_the_file_check_still_runs_when_this_one_fails(tmp_path, monkeypatch, capsys):
    """An error here once ended the whole check with exit 0 and no message."""
    repo = _repo(tmp_path)
    (repo / "grading").mkdir()
    (repo / "grading" / ".deid_master.csv").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "-Af")
    _git(repo, "commit", "-qm", "oops")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()

    def fail(*_):
        raise PermissionError("temp folder")
    monkeypatch.setattr(ferpa_pre_push, "check_destination", fail)
    monkeypatch.setattr(sys, "argv", ["pre-push", "origin", _SITE])
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"refs/heads/x {sha} refs/heads/x {_NULL}\n"))
    monkeypatch.chdir(repo)
    assert ferpa_pre_push.main() == 1
    err = capsys.readouterr().err
    assert "couldn't check" in err and "local-only student data" in err


def test_the_suggested_remote_is_one_that_pushes_to_the_private_repo(
        tmp_path, monkeypatch, capsys):
    """origin fetches the private repo but pushes to the public one, so naming it
    would send the history to the same place again."""
    repo = tmp_path / "course"
    repo.mkdir()
    _git(repo, "init", "-q", ".")
    _git(repo, "remote", "add", "origin", _TWO["origin"])
    _git(repo, "remote", "set-url", "--push", "origin", _SITE)
    monkeypatch.setattr(ferpa_pre_push, "is_public", lambda name, _: name == "org/course-site")
    result, message = ferpa_pre_push.check_destination(repo, _SITE)
    assert result == "block"
    assert "git push https://github.com/prof/course-master.git <your-branch>" in message


def test_all_lookups_share_one_time_limit(tmp_path, monkeypatch):
    repo = tmp_path / "course"
    repo.mkdir()
    _git(repo, "init", "-q", ".")
    for n in range(4):
        _git(repo, "remote", "add", f"r{n}", f"https://github.com/prof/r{n}.git")
    clock, asked = [0.0], []

    def slow(name, timeout):
        asked.append(name)
        clock[0] += 6
        return True if name == "org/course-site" else None
    monkeypatch.setattr(ferpa_pre_push.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(ferpa_pre_push, "is_public", slow)
    assert ferpa_pre_push.check_destination(repo, _SITE)[0] == "note"
    assert len(asked) == 2
