"""Guard — tool strings must not bring back words the glossary retired (#479).

knowledge/glossary.md gives each concept one word and lists the rest under
_Avoid_. The toolkit is renaming its own messages one PR at a time (#480-#483);
without this guard a new tool or message can bring a retired word back the day
after it was removed.

What is scanned: every string literal in lib/tools/*.py except docstrings.
Not only print() arguments: a refusal the guardian RETURNS, a gate message kept
in a constant, and a typed confirmation prompt all reach the user too.
Identifiers (grader_push.py, --push, load_zone2) and the .claude/ferpa_zone2.txt
filename are out of scope; #480 and #483 decide those.

ALLOWLIST is today's count per (tool, word). A new use fails. A rename that
removes uses must lower its count in the same PR, so the list can't go stale.
Some uses are meant to stay (a regex parsing an old log line, a typed
confirmation word); they stay in the list.
"""
import ast
import re
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
TOOLS = REPO_ROOT / "lib" / "tools"
GLOSSARY = REPO_ROOT / "knowledge" / "glossary.md"

# Retired word -> (pattern, the glossary term to use instead).
RETIRED = {
    "Zone 1": (re.compile(r"\bzone[ -]?1\b", re.I), "AI-readable"),
    "Zone 2": (re.compile(r"\bzone[ -]?2\b", re.I), "local only"),
    "course repo": (re.compile(r"\bcourse repo", re.I), "course folder"),
    # A Canvas write. "git push" and the --push flag are git or identifiers,
    # not the retired word; so is the git pre-push hook (see GIT_HOOK).
    "push": (re.compile(r"(?<!git )(?<!--)\bpush(?:ed|es|ing|able)?\b", re.I),
             'update Canvas / update grades in Canvas (write "git push" when it is git)'),
    # Making held grades visible is "post grades" (#607). The --release flag stays (2.x).
    "release": (re.compile(r"(?<!--)\breleas(?:e|ed|es|ing)\b", re.I), "post grades"),
    # A comment is sent; "post" means only making grades visible (#607).
    "post (a comment)": (re.compile(r"\bpost(?:ed|s|ing)?\b(?:\s+\S+){0,3}\s+comments?\b"
                                    r"|\bcomments?\b(?:\s+\S+){0,2}\s+post(?:ed|s|ing)?\b", re.I),
                         "send / sent"),
}

# The git pre-push hook, named the ways the tools name it. Removed before
# matching, so "pre-push" still counts when it means a Canvas write (#483 found
# "the pre-push comment-collision guard", which runs before a Canvas write).
GIT_HOOK = re.compile(r"hooks/pre-push|FERPA pre-push|Git's pre-push|^pre-push$"
                      r"|\bpre-push(?= (?:hook|guard)\b)")

# Today's uses, per (tool, word). Lower a count when a rename removes uses;
# never raise one to make a new use pass. After #483 only these stay, each on
# purpose.
ALLOWLIST = {
    ('grade_guardian.py', 'push'): 1,              # 'push' names the review gate's second checkpoint (an identifier)
    ('grader_push.py', 'push'): 2,                 # .push_log.md regexes still read older `pushed to assignment` lines
    ('sandbox_new_quiz_fixtures.py', 'push'): 1,   # answer text in a sandbox quiz, not a message
    ('cb_report_bug.py', 'post (a comment)'): 1,   # a GitHub issue comment, not a Canvas one
    ('course_engagement_audit.py', 'release'): 1,  # the Rust build folder target/release
    ('fix_group_override_recalc.py', 'release'): 1,  # the Rust build folder target/release
    ('grade_guardian.py', 'release'): 1,           # the release checkpoint's name (an identifier)
    ('update_roadmap_votes.py', 'release'): 1,     # a feature named "Module release scheduler"
    ('vote_feature.py', 'release'): 1,             # a feature named "Module release scheduler"
}


def _docstring_nodes(tree: ast.AST) -> set:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                out.add(id(body[0].value))
    return out


def scan_source(source: str) -> Counter:
    """Count retired words in a module's non-docstring string literals."""
    tree = ast.parse(source)
    skip = _docstring_nodes(tree)
    counts: Counter = Counter()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            text = GIT_HOOK.sub("", node.value)
            for word, (pattern, _) in RETIRED.items():
                counts[word] += len(pattern.findall(text))
    return +counts


def scan_tools() -> dict:
    found = {}
    for path in sorted(TOOLS.glob("*.py")):
        for word, n in scan_source(path.read_text(encoding="utf-8")).items():
            found[(path.name, word)] = n
    return found


# --- the scanner itself ------------------------------------------------------

def test_scanner_catches_a_new_retired_word():
    assert scan_source('print("pushing to Canvas")') == {"push": 1}
    assert scan_source('x = f"see the {n} Zone-2 files"') == {"Zone 2": 1}
    assert scan_source('raise SystemExit("not a course repo")') == {"course repo": 1}
    assert scan_source('print("3 pushable row(s)")') == {"push": 1}
    assert scan_source('h = "skip the pre-push comment-collision guard"') == {"push": 1}


def test_scanner_ignores_git_identifiers_and_docstrings():
    src = ('"""Docstrings explain code: push, Zone 2, course repo."""\n'
           'def f():\n    """push."""\n'
           '    print("run git push, then the pre-push hook")\n'
           '    print("FERPA pre-push guard (.git/hooks/pre-push)")\n'
           '    hook = "pre-push"\n'
           '    print("pass --push to grader_push.py")\n'
           '    return ".claude/ferpa_zone2.txt"\n')
    assert scan_source(src) == {}


def test_every_retired_word_is_on_a_glossary_avoid_list():
    """The list here must come from the glossary, not drift from it."""
    avoid = " ".join(line.lower() for line in GLOSSARY.read_text(encoding="utf-8").splitlines()
                     if line.startswith("_Avoid_:"))
    for word in RETIRED:
        assert word.lower() in avoid, f"{word!r} is not on any _Avoid_ line in {GLOSSARY.name}"


# --- the guard ---------------------------------------------------------------

def test_tool_strings_use_no_retired_word_beyond_the_allowlist():
    found = scan_tools()
    problems = []
    for key in sorted(set(found) | set(ALLOWLIST)):
        tool, word = key
        now, allowed = found.get(key, 0), ALLOWLIST.get(key, 0)
        if now > allowed:
            problems.append(f"lib/tools/{tool}: {now} use(s) of {word!r} (allowlist {allowed}). "
                            f"Use the glossary term: {RETIRED[word][1]}.")
        elif now < allowed:
            problems.append(f"lib/tools/{tool}: {word!r} is down to {now} (allowlist {allowed}). "
                            f"Lower ALLOWLIST[{key!r}] to {now} in this PR so it can't creep back.")
    assert not problems, "\n".join(problems)


# --- the skills (#609) ---------------------------------------------------------
# The playbooks the AI follows must use the words the tools print. Their prose is
# scanned (code spans and fenced blocks are commands and flags, left out) for the
# retired words above plus words the skills used that tool strings don't. Each
# rename PR lowers its skill's counts; a count left above zero is on purpose.

SKILLS = REPO_ROOT / "skills"
SKILL_RETIRED = {
    **RETIRED,
    "dry run": (re.compile(r"\bdry[ -]run", re.I), "preview"),
    "UNSURE": (re.compile(r"\bUNSURE\b"), "Unsure"),
    "value-only": (re.compile(r"\bvalue-only\b", re.I), "grades only"),
    "challenge (for an assignment)": (re.compile(r"\bchallenge(?!-dir)\b", re.I),
                                      "assignment / grading folder"),
    "tier": (re.compile(r"\btiers?\b", re.I), "grade name"),
    "operator-facing scaffolding": (re.compile(r"operator-facing scaffolding", re.I),
                                    "course context"),
}

# Today's uses, per (skill, word). Lower a count when a rename removes uses; never
# raise one to make a new use pass.
SKILL_ALLOWLIST = {
    ("accommodations", "Zone 2"): 1, ("accommodations", "dry run"): 1,
    ("accommodations", "UNSURE"): 1,
    ("audit", "Zone 2"): 1, ("audit", "push"): 3,
    ("course-build", "push"): 12, ("course-build", "dry run"): 1, ("course-build", "UNSURE"): 2,
    ("ferpa-deid", "Zone 1"): 1, ("ferpa-deid", "Zone 2"): 4,
    ("improve", "push"): 1,  # the kanban principle "Pull, don't push" (P-007), not a Canvas write
    ("grading", "Zone 2"): 6, ("grading", "push"): 20, ("grading", "release"): 1,
    ("grading", "post (a comment)"): 2, ("grading", "dry run"): 7, ("grading", "value-only"): 5,
    ("grading", "challenge (for an assignment)"): 1, ("grading", "tier"): 1,
    ("scheduled-peer-review", "course repo"): 4, ("scheduled-peer-review", "dry run"): 4,
    ("voicing", "Zone 2"): 1, ("voicing", "course repo"): 1, ("voicing", "push"): 1,
    ("voicing", "operator-facing scaffolding"): 1, ("voicing", "tier"): 3,
}


def scan_prose(text: str) -> Counter:
    """Count retired words in a skill's prose: code spans and fenced blocks left out."""
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = GIT_HOOK.sub("", re.sub(r"`[^`\n]*`", "", text))
    return +Counter({w: len(p.findall(text)) for w, (p, _) in SKILL_RETIRED.items()})


def scan_skills() -> dict:
    found = {}
    for path in sorted(SKILLS.glob("*/SKILL.md")):
        for word, n in scan_prose(path.read_text(encoding="utf-8")).items():
            found[(path.parent.name, word)] = n
    return found


def test_prose_scanner_leaves_code_out():
    md = ("Run a dry run first, then push.\n`grader_push.py --push --dry-run`\n"
          "```\nuv run python lib/tools/x.py --dry-run\n```\n")
    assert scan_prose(md) == {"dry run": 1, "push": 1}


def test_every_skill_word_is_on_a_glossary_avoid_list():
    avoid = " ".join(line.lower() for line in GLOSSARY.read_text(encoding="utf-8").splitlines()
                     if line.startswith("_Avoid_:"))
    for word in SKILL_RETIRED:
        assert word.lower() in avoid, f"{word!r} is not on any _Avoid_ line in {GLOSSARY.name}"


def test_skills_use_no_retired_word_beyond_the_allowlist():
    found = scan_skills()
    problems = []
    for key in sorted(set(found) | set(SKILL_ALLOWLIST)):
        skill, word = key
        now, allowed = found.get(key, 0), SKILL_ALLOWLIST.get(key, 0)
        if now > allowed:
            problems.append(f"skills/{skill}/SKILL.md: {now} use(s) of {word!r} (allowlist "
                            f"{allowed}). Use the glossary term: {SKILL_RETIRED[word][1]}.")
        elif now < allowed:
            problems.append(f"skills/{skill}/SKILL.md: {word!r} is down to {now} (allowlist "
                            f"{allowed}). Lower SKILL_ALLOWLIST[{key!r}] to {now} in this PR.")
    assert not problems, "\n".join(problems)
