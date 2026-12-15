"""#894: every read of a course's assignments gets the Everyone card's dates.

Canvas's assignment reads apply students' overrides (lesson L39): after one
student's late-grace card, the assignment "is" due when that student is. A read
gets the Everyone card's own dates only with override_assignment_dates=false.
`_everyone_card.install()` (run by `_env_loader`) adds it to every such read.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
import requests

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import _env_loader  # noqa: E402,F401  (installs the Everyone card)
import _everyone_card as ec  # noqa: E402

B = "https://canvas.invalid/api/v1"


@pytest.mark.parametrize("url", [
    f"{B}/courses/5/assignments", f"{B}/courses/5/assignments/77",
    f"{B}/courses/5/assignment_groups", f"{B}/courses/sis_course_id:X/assignments/77/",
    f"{B}/courses/5/assignment_groups/3/assignments",
])
def test_assignment_reads_get_the_everyone_card(url):
    assert ec.wants_everyone_card("GET", url, None)
    assert ec.with_everyone_card({"include[]": "overrides"}) == {
        "include[]": "overrides", "override_assignment_dates": "false"}
    assert ec.with_everyone_card([("a", 1)]) == [("a", 1), ("override_assignment_dates", "false")]
    assert ec.with_everyone_card("a=1") == "a=1&override_assignment_dates=false"


@pytest.mark.parametrize("method,url,params", [
    ("PUT", f"{B}/courses/5/assignments/77", None),                    # a change
    ("GET", f"{B}/courses/5/assignments/77/overrides", None),          # the other cards
    ("GET", f"{B}/courses/5/assignments/77/submissions", None),
    ("GET", f"{B}/users/9/courses/5/assignments", None),               # one student's dates
    ("GET", f"{B}/courses/5/assignments?override_assignment_dates=true", None),
    ("GET", f"{B}/courses/5/assignments", {"override_assignment_dates": "true"}),
    ("GET", f"{B}/courses/5/assignments", [("override_assignment_dates", "true")]),
])
def test_other_requests_and_a_read_that_chooses_are_left_alone(method, url, params):
    assert not ec.wants_everyone_card(method, url, params)


def test_requests_get_sends_it(monkeypatch):
    """Through requests.get and the retry rules (requests.Session.request)."""
    seen = []

    class Stop(Exception):
        pass

    def send(self, prepared, **kw):
        seen.append(prepared.url)
        raise Stop
    monkeypatch.setattr(requests.Session, "send", send)
    for call in (lambda: requests.get(f"{B}/courses/5/assignments/77",
                                      params={"include[]": "overrides"}),
                 lambda: requests.request("GET", f"{B}/courses/5/assignment_groups"),
                 lambda: requests.get(f"{B}/courses/5/assignments/77/overrides")):
        with pytest.raises(Stop):
            call()
    assert "override_assignment_dates=false" in seen[0] and "include%5B%5D=overrides" in seen[0]
    assert "override_assignment_dates=false" in seen[1]
    assert "override_assignment_dates" not in seen[2]


def test_install_wraps_once():
    first = requests.Session.request
    ec.install()
    assert requests.Session.request is first


# --- every tool that reads assignments loads _env_loader (or _everyone_card) ---

# any string naming these paths, however the URL is built ("/assignments/" + id,
# "%s/assignments", "assignments", a discussion's embedded assignment)
READ = re.compile(r"""["'][^"'\n]*\b(?:assignments|assignment_groups|discussion_topics)\b""")
LOADS = re.compile(r"^\s*(?:from|import)\s+_(?:env_loader|everyone_card)\b", re.M)
NOT_CANVAS = {"_course_loader.py": "reads the course folder's saved files, not Canvas",
              "_folders.py": "names course folders; the word is in a message",
              "grade_guardian.py": "a hook: matches commands and reads the saved index"}


def test_every_tool_that_reads_assignments_installs_the_everyone_card():
    srcs = {p.name: p.read_text(encoding="utf-8") for p in TOOLS.glob("*.py")}
    loads = {n for n, s in srcs.items() if LOADS.search(s)}
    bad = []
    for name, src in srcs.items():
        if name in NOT_CANVAS or name in loads or not READ.search(src):
            continue
        # a helper module is covered by the tools that import it
        importers = [n for n, s in srcs.items() if n != name
                     and re.search(rf"^\s*(?:from|import)\s+{Path(name).stem}\b", s, re.M)]
        if importers and all(n in loads for n in importers):
            continue
        bad.append(name)
    assert not bad, ("These read a course's assignments without loading _env_loader, so a "
                     "read can return one student's card as everyone's (L39, #894): "
                     + ", ".join(sorted(bad)))


def test_a_discussions_dates_come_from_its_assignment_read(monkeypatch):
    """A discussion's own read gives one student's card in `assignment` (local Canvas,
    2026-12-15), whatever it's asked; its assignment read gives the Everyone card."""
    import blueprint_sync as bs
    reads = {"/courses/1/discussion_topics/6": {
                 "id": 6, "title": "D", "assignment_id": 154,
                 "assignment": {"due_at": "2027-01-10T06:59:00Z", "lock_at": None}},
             "/courses/1/assignments/154": {
                 "due_at": "2026-12-20T06:59:00Z", "lock_at": "2026-12-21T06:59:00Z"}}
    monkeypatch.setattr(bs, "_get", lambda path, params=None: reads[path])
    d = bs._pull_discussion("1", 6)
    assert (d["due_at"], d["lock_at"]) == ("2026-12-20T06:59:00Z", "2026-12-21T06:59:00Z")
