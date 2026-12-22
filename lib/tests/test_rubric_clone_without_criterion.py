"""Tests — rubric_clone_without_criterion: change a shared rubric for future
assignments only (#425).

One Canvas rubric shared by several assignments can't be edited for some of them:
editing changes every assignment on it, and Canvas marks rubrics shared by several
assignments read-only, regardless of whether scores exist.
The tool copies the rubric without one criterion, scales the rest (criteria AND
their ratings) so the total is unchanged, and moves only the named assignments
onto the copy. This file covers the pure parts; the Canvas side is checked in the
sandbox course.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import rubric_clone_without_criterion as rc  # noqa: E402


def crit(cid, desc, pts, ratings):
    return {"id": cid, "description": desc, "long_description": "", "points": pts,
            "ratings": [{"description": d, "long_description": "", "points": p} for d, p in ratings]}


RUBRIC = [
    crit("a", "Code runs", 4, [("Full", 4), ("Half", 2), ("None", 0)]),
    crit("b", "Write-up", 4, [("Full", 4), ("Some", 1), ("None", 0)]),
    crit("c", "Peer feedback", 2, [("Done", 2), ("Not done", 0)]),
]


def test_dropping_a_criterion_keeps_the_total_and_scales_the_ratings():
    out = rc.without_criterion(RUBRIC, "Peer feedback")
    assert [c["description"] for c in out] == ["Code runs", "Write-up"]
    assert sum(c["points"] for c in out) == 10
    assert [r["points"] for r in out[0]["ratings"]] == [5, 2.5, 0]
    assert [r["points"] for r in out[1]["ratings"]] == [5, 1.25, 0]


def test_rounding_never_changes_the_total():
    three = [crit(str(i), f"C{i}", 1, [("Full", 1), ("None", 0)]) for i in range(4)]
    out = rc.without_criterion(three, "C0")          # 4 points over 3 criteria
    assert round(sum(c["points"] for c in out), 2) == 4
    for c in out:
        assert c["ratings"][0]["points"] == c["points"]   # the top rating is the criterion
        assert all(round(r["points"], 2) == r["points"] for r in c["ratings"])


def test_the_criterion_is_matched_by_its_name_or_id():
    assert len(rc.without_criterion(RUBRIC, "c")) == 2
    assert len(rc.without_criterion(RUBRIC, "  peer FEEDBACK ")) == 2


def test_an_unknown_or_the_only_criterion_is_refused():
    with pytest.raises(ValueError, match="no criterion"):
        rc.without_criterion(RUBRIC, "Spelling")
    with pytest.raises(ValueError, match="only criterion"):
        rc.without_criterion([RUBRIC[0]], "Code runs")
    zero_rest = [crit("a", "Real", 0, [("x", 0)]), crit("b", "Gone", 5, [("y", 5)])]
    with pytest.raises(ValueError, match="worth 0"):
        rc.without_criterion(zero_rest, "Gone")


# --- the run, with Canvas stubbed ---------------------------------------------

class _R:
    def __init__(self, status, body, links=None):
        self.status_code, self._b, self.links, self.text = status, body, links or {}, "x"

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


@pytest.fixture
def canvas(monkeypatch):
    state = {"shows": {101: 9, 102: 9, 103: 9}, "scored": {}, "peer": [], "posts": [],
             "refuse": set(), "rubrics": [{"id": 9, "title": "Shared"}], "free_form": False}
    rubric = {"id": 9, "title": "Shared", "data": RUBRIC,
              "associations": [{"id": 900 + a, "association_id": a, "association_type": "Assignment",
                                "purpose": "grading", "use_for_grading": True} for a in (101, 102, 103)]}

    def get(url, headers=None, params=None, timeout=None):
        if url.endswith("/rubrics"):
            return _R(200, state["rubrics"])
        if "/rubrics/" in url:
            assocs = [a for a in rubric["associations"] if state["shows"][a["association_id"]] == 9]
            return _R(200, {**rubric, "associations": assocs, "assessments": state["peer"],
                            "free_form_criterion_comments": state["free_form"]})
        if url.endswith("/submissions"):
            aid = int(url.split("/assignments/")[1].split("/")[0])
            return _R(200, [{"rubric_assessment": {"x": 1}}] * state["scored"].get(aid, 0))
        aid = int(url.rsplit("/", 1)[1])
        return _R(200, {"rubric_settings": {"id": state["shows"][aid]}})

    def post(url, headers=None, data=None, timeout=None):
        state["posts"].append((url.rsplit("/", 1)[1], data))
        aid = int(data["rubric_association[association_id]"])
        if aid in state["refuse"]:
            return _R(400, {})
        state["shows"][aid] = 50
        if url.endswith("/rubrics"):
            state["rubrics"].append({"id": 50, "title": data["rubric[title]"]})
            return _R(200, {"rubric": {"id": 50}})
        return _R(200, {})
    monkeypatch.setattr(rc.requests, "get", get)
    monkeypatch.setattr(rc.requests, "post", post)
    monkeypatch.setattr(rc, "_env_canvas", lambda: ("fake", "1", "https://canvas.invalid"))
    monkeypatch.setattr(rc, "guard_enforce", lambda *a, **k: state.setdefault("guarded", True))
    return state


ARGS = ["--rubric-id", "9", "--drop", "Peer feedback", "--move", "102,103"]


def test_preview_writes_nothing(canvas, capsys):
    assert rc.main(ARGS) == 0
    out = capsys.readouterr().out
    assert canvas["posts"] == [] and "Stay on the original: [101]" in out and "total still 10" in out


def test_apply_moves_only_the_named_assignments_and_checks_them(canvas, capsys):
    assert rc.main(ARGS + ["--apply"]) == 0
    assert [p[0] for p in canvas["posts"]] == ["rubrics", "rubric_associations"]
    assert canvas["shows"] == {101: 9, 102: 50, 103: 50} and canvas.get("guarded")
    assert "every assignment shows the rubric it should" in capsys.readouterr().out


def test_an_assignment_with_rubric_scores_is_refused(canvas, capsys):
    canvas["scored"] = {103: 4}
    assert rc.main(ARGS + ["--apply"]) == 2
    assert canvas["posts"] == [] and "103 (4 scored)" in capsys.readouterr().err


def test_peer_scores_count_too(canvas, capsys):
    canvas["peer"] = [{"rubric_association_id": 1002}]      # on assignment 102
    assert rc.main(ARGS + ["--apply"]) == 2
    assert canvas["posts"] == [] and "102 (1 scored)" in capsys.readouterr().err


def test_an_assignment_not_on_the_rubric_is_refused(canvas, capsys):
    assert rc.main(["--rubric-id", "9", "--drop", "Peer feedback", "--move", "102,555", "--apply"]) == 2
    assert canvas["posts"] == [] and "555" in capsys.readouterr().err


def test_a_refused_move_is_reported_and_running_again_finishes_it(canvas, capsys):
    canvas["refuse"] = {103}
    assert rc.main(ARGS + ["--apply"]) == 1
    err = capsys.readouterr().err
    assert "103" in err and "reuses the copy" in err and canvas["shows"][101] == 9
    canvas["refuse"], canvas["posts"] = set(), []
    assert rc.main(ARGS + ["--apply"]) == 0
    assert [p[0] for p in canvas["posts"]] == ["rubric_associations"]     # no second copy
    assert canvas["shows"] == {101: 9, 102: 50, 103: 50}


def test_a_repeated_id_moves_once(canvas):
    assert rc.main(["--rubric-id", "9", "--drop", "Peer feedback", "--move", "102,102", "--apply"]) == 0
    assert [p[0] for p in canvas["posts"]] == ["rubrics"]


def test_free_form_comments_are_copied(canvas):
    canvas["free_form"] = True
    rc.main(ARGS + ["--apply"])
    assert canvas["posts"][0][1]["rubric[free_form_criterion_comments]"] == "1"


def test_an_unsure_create_is_reported_as_unsure(canvas, monkeypatch, capsys):
    def dropped(url, **k):
        raise rc.requests.exceptions.ReadTimeout("dropped")
    monkeypatch.setattr(rc.requests, "post", dropped)
    assert rc.main(ARGS + ["--apply"]) == 1
    err = capsys.readouterr().err
    assert "Unsure" in err and "finds the copy by its title" in err


def test_a_rating_above_its_criterion_is_capped_with_a_warning():
    rc.CLAMPED.clear()
    odd = [crit("a", "A", 3, [("Top", 3), ("Extra", 5)]), crit("b", "B", 3, [("Top", 3)])]
    out = rc.without_criterion(odd, "B")
    assert out[0]["ratings"][1]["points"] == out[0]["points"] and rc.CLAMPED == ["A: Extra"]


def test_ratings_in_ascending_order_and_no_ratings_scale_too():
    asc = [crit("a", "A", 2, [("None", 0), ("Full", 2)]), crit("b", "B", 2, []),
           crit("c", "C", 4, [("Full", 4)])]
    out = rc.without_criterion(asc, "C")
    assert [r["points"] for r in out[0]["ratings"]] == [0, 4] and out[1]["ratings"] == []


def test_an_outcome_linked_criterion_is_refused():
    linked = [dict(crit("a", "A", 2, [("Full", 2)]), learning_outcome_id=7), crit("b", "B", 2, [])]
    with pytest.raises(ValueError, match="outcome"):
        rc.without_criterion(linked, "B")
