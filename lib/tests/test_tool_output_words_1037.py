"""Tools that change Canvas speak the glossary's words, not Canvas's internal names (#1037).

Reads the text of every message these tools print. test_retired_glossary_words.py checks the
words the glossary retired, in every tool."""
import ast
import re
import sys
from collections import Counter
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path[:0] = [str(TOOLS), str(Path(__file__).parent)]
import grade_guardian as gg  # noqa: E402

WORDS = {
    "a Canvas type name": (re.compile(r"\b(?:SubHeader|ExternalUrl|ExternalTool|WikiPage|DiscussionTopic)s?\b"),
                           "text header, link, external tool, page, discussion"),
    "FAILED": (re.compile(r"\bFAILED\b|\bERROR:?\s*(?:Done|Not done|Unsure|Not tried)\b"),
               "Not done, Unsure or Not tried, whichever it is"),
    "Assign To": (re.compile(r"\bAssign To\b"), "Assign to, or Assign-to card"),
    "dry run": (re.compile(r"\bdry[ -]run\b(?<!--dry-run)", re.I), "Preview"),
    "rate limited": (re.compile(r"\brate[ -]limited\b|\bthrottled\b", re.I), "Busy"),
    "rejected": (re.compile(r"\brejected\b", re.I), "Refused"),
}
_PRINTS = {"print", "_print", "SystemExit", "exit"}

# Today's uses. Lower a count when you fix one; never raise it.
ALLOWED: dict[tuple[str, str], int] = {
    ("blueprint_orphan_pages.py", "dry run"): 4,
    ("blueprint_sync.py", "FAILED"): 7,
    ("canvas_quiz_questions.py", "FAILED"): 2,
    ("canvas_sync.py", "FAILED"): 9,
    ("canvas_sync.py", "dry run"): 3,
    ("course_mirror.py", "FAILED"): 9,
    ("course_quality_check.py", "FAILED"): 1,
    ("course_quality_check.py", "dry run"): 2,
    ("exempt_by_date.py", "dry run"): 2,
    ("grader_correct.py", "dry run"): 1,
    ("grader_letter_comments.py", "dry run"): 1,
    ("grader_post_policy.py", "dry run"): 4,
    ("grader_push_comments.py", "dry run"): 1,
    ("grader_quiz_clear_pending.py", "dry run"): 2,
    ("grader_quiz_mirror.py", "dry run"): 1,
    ("grader_standing.py", "dry run"): 1,
    ("grading_scheme_setup.py", "dry run"): 1,
    ("module_settings_sync.py", "FAILED"): 1,
    ("new_quiz_crud_probe.py", "dry run"): 1,
    ("peer_review_assign.py", "dry run"): 1,
    ("peer_review_schedule.py", "dry run"): 1,
    ("peer_review_setup.py", "dry run"): 1,
    ("rubric_recommender.py", "FAILED"): 1,
    ("sandbox_new_quiz_fixtures.py", "dry run"): 1,
    ("sandbox_rubric_fixtures.py", "FAILED"): 1,
    ("student_late_accommodation.py", "Assign To"): 1,
    ("submit_on_behalf.py", "dry run"): 1,
}


def scan(source: str) -> Counter:
    found: Counter = Counter()
    for call in ast.walk(ast.parse(source)):
        if isinstance(call, ast.Call) and getattr(call.func, "id", getattr(call.func, "attr", "")) in _PRINTS:
            for part in ast.walk(call):
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    for word, (pattern, _) in WORDS.items():
                        found[word] += len(pattern.findall(part.value))
    return +found


def test_the_scan_sees_a_message_and_not_other_text():
    assert scan('print(f"  FAILED: Not done {x}")') == {"FAILED": 1}
    assert scan('raise SystemExit("A SubHeader item")') == {"a Canvas type name": 1}
    assert scan('if kind == "SubHeader": print("Open Assign to")') == {}


def test_messages_use_the_glossarys_words():
    now = {(t, w): n for t in gg.CANVAS_WRITERS if (TOOLS / t).is_file()
           for w, n in scan((TOOLS / t).read_text(encoding="utf-8")).items()}
    wrong = [f"{t}: {now.get((t, w), 0)} of {w!r}, {ALLOWED.get((t, w), 0)} allowed. Say: {WORDS[w][1]}. "
             "(Fewer than allowed? Lower the count here.)"
             for t, w in sorted(now.keys() | ALLOWED.keys()) if now.get((t, w), 0) != ALLOWED.get((t, w), 0)]
    assert not wrong, "\n".join(wrong)
