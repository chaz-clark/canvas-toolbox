#!/usr/bin/env python3
"""pre-push FERPA guard — the git layer (#285).

WHY THIS EXISTS
  `grade_guardian` stops the AGENT reading or shell-reading a Zone-2 file. Nothing
  stopped the same data reaching a remote. All three incidents in the constitution's
  record are agent-side; that isn't evidence the git layer is safe, only that it
  hasn't been exercised. And unlike a bad read, **a push cannot be undone** — it is
  cloned, cached and indexed by things you don't control.

WHY NOT JUST A pre-commit HOOK
  A commit hook catches a mistake as you make it and misses: anything committed
  before the hook existed, anything committed with --no-verify, anything committed
  on another machine, and anything correct at commit time that a LATER ignore-rule
  change exposes. That last one is the one that actually happened: a consumer
  inverted a grading ignore block from deny-with-allowlist to source-tracked-by-
  default, and the blanket line removed had been the sole cover for three other
  name-bearing paths. Nothing about that sequence is visible to a commit hook. It is
  visible at push.

  So this checks the COMMIT RANGE, not the working tree. History is what gets
  published; a later commit deleting a file does not unpublish it.

ONE PATTERN LIST, NOT TWO
  Patterns come from `grade_guardian.load_zone2()` — the same `.claude/local_only.txt`
  the agent-layer hook reads. A second list would drift, which is the exact bug 1.16.0
  fixed one layer down after `_FERPA_PATH` and `_FERPA_FILE` had already diverged.

GRADED, NOT ALL-ON
  Path checks run by default: cheap, deterministic, near-zero false positives.
  Content scans are OPT-IN (`touch .claude/ferpa_scan_content`) because a roster
  surname scan blocks on any tracked file containing a common surname — ordinary
  prose, citations and package names all trip it, and for an operator who can't read
  the regex that's an unexplainable wall in front of their own work.

  It never silently degrades. If a scan is skipped, it says so — a guard that quietly
  does less is the same false confidence #278 was filed about.

FILENAMES ARE WITHHELD FROM OUTPUT
  A matched path may itself carry a student name (`submissions_raw/Lastname_First…`).
  The report names the PATTERN and the containing directory, never the leaf, and
  tells the operator how to list them locally.

WHERE IT'S GOING, NOT ONLY WHAT'S IN IT
  A private course folder can also be connected to a public repo (a course website,
  say). One push there publishes the whole private history, and deleting the branch
  afterward doesn't take it back. So a push to a public GitHub repo is refused when
  another GitHub remote of the same folder is private. Both are asked signed out,
  with git itself. GitHub is asked only when the folder is also connected to another
  GitHub repo than the one being pushed to. If it can't be asked, or this check fails,
  the push goes on to the file check and says so.

HOW GIT INVOKES IT
  Installed at `.git/hooks/pre-push` by cb_update. Git runs it as
  `pre-push <remote name> <url>` (the hook script passes both on) and pipes
  `<local ref> <local sha> <remote ref> <remote sha>` lines on stdin. Exit non-zero
  blocks the push. Fails OPEN on internal error — a guardrail must never brick a repo.

  NOT via `core.hooksPath`: that is consulted INSTEAD OF `.git/hooks/`, so setting it
  makes an existing `.git/hooks/pre-commit` inert (and `pre-commit install` then
  refuses to run). Installing to the path git already reads avoids that entirely, and
  cb_update is itself the per-clone step, which is what "hooks aren't cloned" needs.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass

try:
    from grade_guardian import load_zone2, load_zone2_exempt, compile_zone2, credential_path_re
except ImportError:                      # standalone / partial vendoring
    load_zone2 = load_zone2_exempt = compile_zone2 = credential_path_re = None

_NULL_SHA = "0" * 40
_SCAN_CONTENT_FLAG = ".claude/ferpa_scan_content"

# A uid -> name mapping in any serialization: the single most dangerous artifact,
# because it re-identifies every code in the repo at once. Deterministic enough to
# be worth scanning for; unlike a surname it can't collide with ordinary prose.
# `[ ,]{1,2}` not `[ ,]`: the CSV form is `900005,"Dot, Dana"` — a comma AND a
# space between the name parts. That's the .deid_master.csv shape, i.e. the case this
# most needs to catch. Deliberately not `\s`, which would span newlines.
_UID_NAME_MAP = re.compile(
    r"""["']?\b\d{4,9}\b["']?[ ]*[:=,][ ]*["'][A-Z][a-z]+(?:[ ,]{1,2}[A-Z][a-z]+)+["']"""
)


def parse_push_specs(stdin_text: str) -> list[tuple[str, str]]:
    """Git's pre-push stdin → [(local_sha, remote_sha)] worth checking.

    Skips branch DELETIONS (local sha all-zeros): nothing is being published. A
    remote sha of all-zeros means a NEW branch — the caller resolves that range
    against all remotes rather than a nonexistent base."""
    out = []
    for line in stdin_text.splitlines():
        parts = line.split()
        if len(parts) != 4:
            continue
        _, local_sha, _, remote_sha = parts
        if local_sha == _NULL_SHA:
            continue                       # deleting a ref — publishes nothing
        out.append((local_sha, remote_sha))
    return out


def range_args(local_sha: str, remote_sha: str,
               remote_name: str | None = None) -> list[str]:
    """`git log` args for the commits this push would publish.

    New branch (remote all-zeros) is the case a naive `remote..local` gets wrong —
    there is no base, so exclude what the remote being pushed to already has rather
    than walking the repo's entire history. Only THAT remote (#587): a new, empty
    remote receives commits that only origin had, so `--remotes` (any remote) would
    wave through a protected file origin already holds. Without a name (git passes
    one; a bare URL matches no remote-tracking refs and so checks everything) it
    falls back to any remote."""
    if remote_sha == _NULL_SHA:
        return [local_sha, "--not",
                f"--remotes={remote_name}" if remote_name else "--remotes"]
    return [f"{remote_sha}..{local_sha}"]


def _git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args],
                       capture_output=True, text=True, errors="replace")
    return r.stdout if r.returncode == 0 else ""


def _name_status(repo: Path, args: list[str]) -> list[list[str]]:
    """`git log --name-status` rows over the range, split on tabs. Rename detection
    is forced on (`-M`), whatever the user's diff.renames says, so a moved file
    reads as `R<score> old new` rather than a delete plus an add."""
    out = _git(repo, "log", "--format=", "--name-status", "-M", *args)
    return [ln.split("\t") for ln in out.splitlines() if "\t" in ln]


def changed_paths(repo: Path, args: list[str]) -> list[str]:
    """Every path whose content the commits in range send, deduped. Read over the
    RANGE (not the worktree) so a file added and later deleted is still caught —
    the commit that added it lists it, and it is in the history being published
    either way.

    A plain deletion is left out (#587): a commit that only removes a file sends
    none of its content, and blocking it left `--no-verify` as the only way to stop
    tracking a file committed by mistake. A RENAME counts both paths: the content
    goes out under the new name, which may match no pattern, so the old name is what
    gives it away. A rewrite too heavy for git to call a rename sends new content,
    which only the content scan can judge (as with a copy)."""
    paths = set()
    for row in _name_status(repo, args):
        if row[0].startswith("D"):
            continue
        paths.update(p.strip() for p in row[1:] if p.strip())
    return sorted(paths)


def deleted_paths(repo: Path, args: list[str]) -> list[str]:
    """Paths the range stops tracking (plain deletions)."""
    return sorted({row[1].strip() for row in _name_status(repo, args)
                   if row[0].startswith("D") and len(row) > 1})


class _EitherMatches:
    """`.search()` over two matchers — kept as objects, not a joined regex, so the
    Zone-2 exemptions (#374) still apply to the Zone-2 half only."""
    def __init__(self, a, b):
        self._a, self._b = a, b

    def search(self, s):
        return self._a.search(s) or self._b.search(s)


def match_paths(paths: list[str], path_re) -> list[str]:
    return [p for p in paths if path_re.search(p)]


def scan_content(repo: Path, args: list[str], paths: list[str],
                 roster: list[str]) -> list[str]:
    """OPT-IN. Returns the paths whose blob in this range carries a uid->name map or
    a roster surname. Reads blobs from git rather than the worktree, since the
    worktree may no longer contain what history does."""
    hits = []
    for p in paths:
        blob = ""
        for sha in _git(repo, "log", "--format=%H", *args).split():
            blob = _git(repo, "show", f"{sha}:{p}")
            if blob:
                break
        if not blob:
            continue
        if _UID_NAME_MAP.search(blob):
            hits.append(p)
            continue
        for name in roster:
            if name and re.search(rf"\b{re.escape(name)}\b", blob):
                hits.append(p)
                break
    return hits


def _load_roster(repo: Path) -> list[str]:
    """Surnames for the opt-in scan. Reading `.known_names.txt` here is the same
    sanctioned exception `grader_name_leak_check.py` already relies on — a local
    tool may read it; nothing is surfaced to an LLM and no name is ever printed."""
    try:
        text = (repo / "grading" / ".known_names.txt").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return []
    names = []
    for raw in text.splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            names.extend(t for t in re.split(r"[\s,]+", line) if len(t) >= 4)
    return sorted(set(names))


def _dirs_of(paths: list[str]) -> list[str]:
    """Containing directories, deduped. The LEAF is withheld deliberately — a
    matched filename may itself carry a student name."""
    return sorted({(str(Path(p).parent) + "/").replace("./", "") or "./" for p in paths})


def format_block(path_hits: list[str], content_hits: list[str],
                 scanned_content: bool) -> str:
    """The denial an operator actually has to act on. A blocked push arrives at the
    moment someone is trying to share their work, and the honest remedy (rewriting
    history) is beyond most faculty — so this leads with the fix that does NOT
    require it. A message that only says what is wrong produces `--no-verify`."""
    n = len(set(path_hits) | set(content_hits))
    lines = [
        "",
        "⛔ GIT PUSH BLOCKED — local-only student data (FERPA) in the commits being sent.",
        "",
        f"  {n} file(s) in this git push match a protected pattern.",
        "  Filenames are withheld here on purpose — a matched filename may itself",
        "  contain a student name. Directories only:",
        "",
    ]
    for d in _dirs_of(path_hits + content_hits):
        lines.append(f"      {d}")
    if content_hits:
        lines += ["", "  Some matched on CONTENT (a uid→name map or a roster name),",
                  "  not just their path."]
    if not scanned_content:
        lines += ["", "  NOTE: content scanning is OFF (path checks only). Enable with",
                  f"  `touch {_SCAN_CONTENT_FLAG}` — it catches name-bearing files at",
                  "  unremarkable paths, at the cost of occasional false positives."]
    lines += [
        "",
        "WHAT TO DO — in order:",
        "",
        "  1. See which files, locally:",
        "       git log --format= --name-only -M --diff-filter=d <your-branch> | sort -u",
        "",
        "  2. If they should never have been committed, the SAFEST fix — no history",
        "     rewriting, nothing destructive:",
        "       git switch -c clean-work            # fresh branch",
        "       # re-add only the files you mean to publish, commit, then:",
        "       git push -u origin clean-work",
        "",
        "  3. Rewriting history (git filter-repo, interactive rebase) removes them",
        "     from past commits, but is easy to get wrong and rewrites what others",
        "     may have pulled. Ask before doing this on a shared repo.",
        "",
        "  4. FALSE POSITIVE? If the match carries no student data, narrow the",
        "     pattern in .claude/local_only.txt — don't disable the hook.",
        "",
        "  --no-verify would publish this. That cannot be undone.",
        "",
    ]
    return "\n".join(lines)


_LOOKUP_SECONDS = 10          # for all of one push's lookups together
_NOT_CHECKED = ("  Note: couldn't check whether this git push goes from a private repo to a "
                "public one.")
_GITHUB_URL = re.compile(
    r"^(?:(?:https?|ssh|git)://(?:[^@/]+@)?(?:www\.|ssh\.)?github\.com(?::\d+)?/|(?:[^@/]+@)?github\.com:/?)"
    r"([^/]+/[^/]+?)(?:\.git)?/?$", re.IGNORECASE)


def github_repo(url: str) -> str | None:
    """`owner/name` in lower case for a github.com address, else None."""
    m = _GITHUB_URL.match(url.strip())
    return m.group(1).lower() if m else None


def is_public(repo_name: str, timeout: float) -> bool | None:
    """Can anyone read this GitHub repo without signing in? None = couldn't tell.

    Asked with git, not urllib: a python.org Python on a Mac may have no
    certificates. It runs in an empty home folder, without the hook's GIT_* variables,
    so no saved sign-in or address rewrite makes a private repo look public. GitHub
    asks for a sign-in for a private repo and a missing one alike; both are False."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    with tempfile.TemporaryDirectory() as empty:
        env.update(HOME=empty, USERPROFILE=empty, XDG_CONFIG_HOME=empty,
                   GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="", SSH_ASKPASS="", LC_ALL="C")
        try:
            r = subprocess.run(
                ["git", "-c", "credential.helper=", "-c", "core.askPass=",
                 "ls-remote", f"https://github.com/{repo_name}.git", "HEAD"],
                cwd=empty, env=env, capture_output=True, text=True, errors="replace",
                timeout=timeout)
        except (OSError, subprocess.SubprocessError):
            return None
    if r.returncode == 0:
        return True
    return False if re.search(r"could not read Username|Authentication failed|not found",
                              r.stderr) else None


def check_destination(repo: Path, url: str) -> tuple[str, str]:
    """`("block" | "note" | "", message)` for a push to `url`."""
    dest = github_repo(url)
    if not dest:
        return "", ""
    others: dict[str, str] = {}      # repo -> the remote that pushes to it, if any
    for line in _git(repo, "remote", "-v").splitlines():
        name, _, rest = line.partition("\t")
        address, _, use = rest.rpartition(" (")
        other = github_repo(address)
        if other and other != dest:
            others[other] = others.get(other) or ("" if use.startswith("fetch") else name)
    if not others:
        return "", ""
    deadline = time.monotonic() + _LOOKUP_SECONDS

    def ask(name: str) -> bool | None:
        left = deadline - time.monotonic()
        return is_public(name, left) if left > 0 else None

    dest_public = ask(dest)
    if dest_public is None:
        return "note", _NOT_CHECKED
    if not dest_public:
        return "", ""
    unanswered = False
    for other, remote in others.items():
        public = ask(other)
        if public is False:
            return "block", format_destination_block(dest, other, remote)
        unanswered = unanswered or public is None
    return ("note", _NOT_CHECKED) if unanswered else ("", "")


def format_destination_block(dest: str, private: str, private_remote: str) -> str:
    return "\n".join([
        "",
        "⛔ GIT PUSH BLOCKED — this would send a private folder's history to a public repo.",
        "",
        f"  Going to:          {dest} (anyone can read it)",
        f"  Also connected to: {private} (private, or no longer exists)",
        "",
        "  Every commit on the branch would be public, older ones included. Deleting",
        "  the branch afterward doesn't take them back.",
        "",
        "WHAT TO DO:",
        "",
        "  - Meant for the private repo? Name it:",
        f"       git push {private_remote or f'https://github.com/{private}.git'} <your-branch>",
        "",
        "  - That repo no longer exists? Remove the folder's old connection to it",
        "    (git remote -v lists them, git remote remove <name> removes one).",
        "",
        "  - Meant to publish something? Copy only those files into the public repo's",
        "    own folder, then commit and git push from there.",
        "",
        "  --no-verify would publish it all. That cannot be undone.",
        "",
    ])


HOOK_BODY = """\
#!/bin/sh
# canvas-toolbox FERPA pre-push guard (#285). Reinstalled by cb_update.
# FAILS OPEN if the toolkit is missing — a guardrail must never brick a repo.
f="$(git rev-parse --show-toplevel)/{subdir}/lib/tools/ferpa_pre_push.py"
[ -f "$f" ] || exit 0
# Run the first interpreter that actually starts (#467). On Windows `python3` is
# often the Microsoft Store stub: on PATH, but it only prints an install prompt
# and exits non-zero, so probe each candidate instead of trusting `command -v`.
for py in python3 python py; do
  "$py" -c "" </dev/null >/dev/null 2>&1 && exec "$py" "$f" "$@"
done
command -v uv >/dev/null 2>&1 && exec uv run --no-project python "$f" "$@"
echo "GIT PUSH BLOCKED: canvas-toolbox FERPA guard found no working Python (tried python3, python, py, uv)." >&2
exit 1
"""


def ensure_pre_push_hook(repo: Path, toolkit_subdir: str, apply: bool) -> str:
    """Install `.git/hooks/pre-push`. Returns present/would-install/installed/
    skip-foreign/no-git.

    Deliberately NOT `core.hooksPath`: git consults that INSTEAD OF `.git/hooks/`,
    so setting it silently disables an existing `.git/hooks/pre-commit` (and
    `pre-commit install` then refuses to run at all). Writing the file git already
    reads has no such collateral. The "hooks aren't cloned" problem is real — and is
    solved by cb_update being the per-clone step, not by moving the hooks directory.

    Never clobbers a hook we didn't write."""
    hooks = repo / ".git" / "hooks"
    if not (repo / ".git").is_dir():
        return "no-git"
    body = HOOK_BODY.format(subdir=toolkit_subdir)
    target = hooks / "pre-push"
    if target.is_file():
        existing = target.read_text(encoding="utf-8", errors="replace")
        if "canvas-toolbox FERPA pre-push guard" not in existing:
            return "skip-foreign"          # someone else's hook — theirs to keep
        if existing == body:
            return "present"
    if not apply:
        return "would-install"
    hooks.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    target.chmod(0o755)
    return "installed"


def main() -> int:
    force_utf8_console()
    if "--help" in sys.argv[1:]:
        print(__doc__.split("\n")[0])
        return 0
    if load_zone2 is None:
        return 0                            # no pattern source → fail open
    repo = Path(_git(Path.cwd(), "rev-parse", "--show-toplevel").strip() or ".")
    # Git runs the hook as `pre-push <remote name> <url>`.
    remote_name = next((a for a in sys.argv[1:2] if not a.startswith("-")), None)
    try:
        specs = parse_push_specs(sys.stdin.read())
    except (OSError, ValueError):
        return 0
    if not specs:
        return 0

    try:
        result, message = check_destination(repo, sys.argv[2] if len(sys.argv) > 2 else "")
    except Exception:                   # noqa: BLE001 — the file check below must still run
        result, message = "note", _NOT_CHECKED
    if message:
        print(message, file=sys.stderr)
    if result == "block":
        return 1

    entries, _ = load_zone2(repo)
    zone2_re, _ = compile_zone2(entries, load_zone2_exempt(repo))
    # Credentials too (#288). `.env` is gitignored today — but #285 exists because an
    # ignore-rule restructure quietly stopped covering three paths, and a pushed token
    # is usable by anyone who finds it the moment it lands.
    cred_re = credential_path_re() if credential_path_re else None
    path_re = _EitherMatches(zone2_re, cred_re) if cred_re else zone2_re
    scan_on = (repo / _SCAN_CONTENT_FLAG).exists()
    roster = _load_roster(repo) if scan_on else []

    path_hits, content_hits, untracked = [], [], []
    for local_sha, remote_sha in specs:
        args = range_args(local_sha, remote_sha, remote_name)
        paths = changed_paths(repo, args)
        path_hits += match_paths(paths, path_re)
        untracked += match_paths(deleted_paths(repo, args), path_re)
        if scan_on:
            rest = [p for p in paths if p not in set(path_hits)]
            content_hits += scan_content(repo, args, rest, roster)

    if not (path_hits or content_hits):
        if untracked:
            print(f"  Note: this git push stops tracking {len(set(untracked))} local-only "
                  "file(s). That keeps them out of future commits, but a copy sent by an "
                  "earlier git push stays in the remote's history.", file=sys.stderr)
        return 0
    print(format_block(sorted(set(path_hits)), sorted(set(content_hits)), scan_on),
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:                       # noqa: BLE001 — fail OPEN, always
        raise SystemExit(0) from None
