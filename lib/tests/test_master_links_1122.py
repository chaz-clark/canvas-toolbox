"""#1122 part B: the Blueprint update never sends a link to the Master."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _master_links as ml  # noqa: E402
import blueprint_sync as bs  # noqa: E402

M, B = 30, 31
LISTS = {
    "/courses/30/assignments": [{"id": 315, "name": "Essay"}, {"id": 316, "name": "Only here"}, {"id": 317, "name": "Twin"}],
    "/courses/31/assignments": [{"id": 319, "name": " essay "}, {"id": 320, "name": "Twin"}, {"id": 321, "name": "Twin"}],
    "/courses/30/pages": [{"url": "reading", "page_id": 5, "title": "Reading"},
                          {"url": "café", "page_id": 7, "title": "Café"}],
    "/courses/30/external_tools": [{"id": 8, "name": "Tool"}],
    "/courses/31/external_tools": [{"id": 9, "name": "Tool"}],
    "/courses/31/pages": [{"url": "cafe-2", "page_id": 8, "title": "Café"}, {"url": "reading-2", "page_id": 6, "title": "Reading"}],
    "/courses/30/folders": [{"id": 1, "full_name": "course files/a"}, {"id": 2, "full_name": "course files/b"}],
    "/courses/31/folders": [{"id": 3, "full_name": "course files/a"}, {"id": 4, "full_name": "course files/b"}],
    "/courses/30/files": [{"id": 160, "folder_id": 2, "display_name": "chart.pdf"}],
    "/courses/31/files": [{"id": 164, "folder_id": 4, "display_name": "chart.pdf"},
                          {"id": 165, "folder_id": 3, "display_name": "chart.pdf"}],
    "/courses/30/modules": [{"id": 32, "name": "Week 1"}, {"id": 33, "name": "Week 2"}],
    "/courses/31/modules": [{"id": 34, "name": "Week 1"}, {"id": 35, "name": "Week 2"}],
    "/courses/30/modules/32/items": [{"id": 67, "type": "Page", "title": "Overview"}],
    "/courses/30/modules/33/items": [{"id": 68, "type": "Page", "title": "Overview"}],
    "/courses/31/modules/34/items": [{"id": 71, "type": "Page", "title": "Overview"}],
    "/courses/31/modules/35/items": [{"id": 72, "type": "Page", "title": "Overview"}],
}


def _to(html, lists=LISTS):
    return ml.rewrite(html, M, B, ml.Matcher(lists.get, M, B))


@pytest.mark.parametrize("sent, expected", [
    ('href="/courses/30/assignments/315"', 'href="/courses/31/assignments/319"'),
    ('href="https://c.invalid/courses/30/assignments/315?wrap=1#x"', 'href="https://c.invalid/courses/31/assignments/319?wrap=1#x"'),
    ('data-api-endpoint="https://c.invalid/api/v1/courses/30/pages/reading"',
     'data-api-endpoint="https://c.invalid/api/v1/courses/31/pages/reading-2"'),
    ('src="/courses/30/files/160/preview?verifier=KEY&amp;wrap=1"', 'src="/courses/31/files/164/preview?wrap=1"'),
    ('src="/courses/30/files/160?wrap=1&amp;verifier=KEY"', 'src="/courses/31/files/164?wrap=1"'),
    ('src="/courses/30/files/160/download?verifier=KEY"', 'src="/courses/31/files/164/download"'),
    ('href="/courses/30/modules/items/68"', 'href="/courses/31/modules/items/72"'),
    ('href="/courses/30/modules/33"', 'href="/courses/31/modules/35"'),
    ('href="/courses/30/modules#module_33"', 'href="/courses/31/modules#module_35"'),
    ('href="/courses/30/assignments/syllabus"', 'href="/courses/31/assignments/syllabus"'),
    ('href="/courses/30/grades"', 'href="/courses/31/grades"'),
    ('href="/courses/30"', 'href="/courses/31"'),
    ('href="/courses/30#module_33"', 'href="/courses/31/modules#module_35"'),
    ('href="/courses/30/modules/#context_module_33"', 'href="/courses/31/modules#context_module_35"'),
    ('href="/courses/30/files?preview=160"', 'href="/courses/31/files?preview=164"'),
    ('href="/courses/30/files/folder/b?preview=160&amp;x=1"', 'href="/courses/31/files/folder/b?preview=164&amp;x=1"'),
    ('href="/courses/30/assignments/315?module_item_id=67"', 'href="/courses/31/assignments/319"'),
    ('href="/courses/30/assignments/315?module_item_id=67#top"', 'href="/courses/31/assignments/319#top"'),
    ('href="/courses/30/external_tools/77"', 'href="/courses/31/external_tools/77"'),        # the account's
    ('href="/courses/30/external_tools/8"', 'href="/courses/31/external_tools/9"'),          # the course's own
    ('x="/api/v1/courses/30/external_tools/sessionless_launch?url=a"',
     'x="/api/v1/courses/31/external_tools/sessionless_launch?url=a"'),
    ('href="/courses/30/pages/caf%C3%A9"', 'href="/courses/31/pages/cafe-2"'),
    ("(see /courses/30/assignments/315).", "(see /courses/31/assignments/319)."),
    ('href="/courses/301/assignments/315" and /courses/99/files/160', 'href="/courses/301/assignments/315" and /courses/99/files/160'),
    (None, ""),
])
def test_a_link_leads_to_the_blueprints_own_item(sent, expected):
    assert _to(sent) == (expected, [])


@pytest.mark.parametrize("sent, why", [
    ("/courses/30/assignments/316", "the Blueprint has no assignment titled 'only here'"),
    ("/courses/30/assignments/317", "the Blueprint has 2 of the assignment titled 'twin'"),
    ("/courses/30/assignments/999", "the Master has no such assignment now"),
    ("/courses/30/quizzes/60", "Canvas couldn't be read"),
    ("/courses/30/question_banks/5", "this kind of link can't be matched"),
    ("/courses/30/files?preview=161", "the Master has no such file now"),
    ("retrieve?url=https%3A%2F%2Fc%2Fcourses%2F30%2Fpages", "this kind of link can't be matched"),
])
def test_a_link_without_one_match_is_named(sent, why):
    new, problems = _to(f'<a href="{sent}" data-api-endpoint="{sent}">x</a>')
    assert len(problems) == 1 and why in problems[0]
    assert ml.count(new, M) == 2                                    # left as it was: not to be sent


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A Master and its Blueprint copy with one of each item, and a Canvas that only answers."""
    monkeypatch.chdir(tmp_path)
    sent = {}
    for name, value in {"MASTER_COURSE_ID": "30", "BLUEPRINT_COURSE_ID": "31", "_check_env": lambda: None,
                        "_read_list": lambda p: LISTS.get(p, []) + [
                            {"id": 9, "url": "p", "published": True}], "_get": lambda *a, **k: [],
                        "_log": lambda *a: None}.items():
        monkeypatch.setattr(bs, name, value)
    monkeypatch.setattr(bs._assign_to_limit, "keep", lambda *a: {})
    monkeypatch.setattr(bs, "_put", lambda path, payload=None, **k: sent.update({path: payload}) or {})
    good, bad = "/courses/30/assignments/315", "/courses/30/assignments/316"
    bs.MASTER_DIR.mkdir(parents=True)
    bs.BLUEPRINT_DIR.mkdir(parents=True)

    def build(link):
        files, maps = {}, {}
        for kind, name, text in (("Page", "p.html", None), ("Assignment", "a.json", "description"),
                                 ("Quiz", "q.json", "description"), ("Discussion", "d.json", "message")):
            fp = bs.MASTER_DIR / name
            fp.write_text(json.dumps({text: link, "title": kind}) if text else link)
            files[str(fp)] = {"type": kind, "title": kind}
            maps[str(fp)] = {"blueprint_canvas_id": 9, "blueprint_page_url": "p"}
        index = {"files": files}
        for key in ("homepage", "syllabus"):
            fp = bs.MASTER_DIR / f"{key}.html"
            fp.write_text(link)
            index[key] = {"filepath": str(fp)}
        bs._save_json(bs.MASTER_INDEX, index)
        bs._save_json(bs.BLUEPRINT_INDEX, {"blueprint_course_id": "31", "mappings": maps, "homepage": {"page_url": "home"}})
        bs.cmd_push()
        return {k: json.dumps(v) for k, v in sent.items()}
    return build, good, bad


PLACES = ("/courses/31/pages/home", "/courses/31", "/courses/31/pages/p", "/courses/31/assignments/9",
          "/courses/31/quizzes/9", "/courses/31/discussion_topics/9")


def test_the_update_points_every_kind_of_item_at_the_blueprint(folder, capsys):
    build, good, _ = folder
    sent = build(good)
    for place in PLACES:
        assert "/courses/31/assignments/319" in sent[place] and "/courses/30/" not in sent[place], place
    assert "0 not done" in capsys.readouterr().out


def test_an_item_with_an_unmatched_link_isnt_sent(folder, capsys):
    build, _, bad = folder
    sent = build(bad)
    assert not any("courses/30" in body or "Only" in body for body in sent.values())
    assert set(sent) & set(PLACES) <= {"/courses/31"} and "syllabus_body" not in sent.get("/courses/31", "")
    out = capsys.readouterr().out
    assert out.count("Not sent: it links to the Master") == 6 and "6 not done" in out
    assert "the Blueprint has no assignment titled 'only here'" in out


def test_an_unsent_item_isnt_published_in_its_module(folder, monkeypatch):
    """Publishing a quiz's item saves the quiz, which can assign hidden work to everyone (L67)."""
    build, good, bad = folder
    forms = []
    monkeypatch.setattr(bs, "_put", lambda path, payload=None, form=None: forms.append((path, form)) or {})
    for root, published in ((bs.MASTER_DIR, True), (bs.BLUEPRINT_DIR, False)):
        (root / "w1").mkdir()
        bs._save_json(root / "w1" / "_module.json", {
            "title": "W1", "canvas_id": 5, "published": True,
            "items": [{"title": t, "type": t, "module_item_id": n, "published": published, "content_id": 9,
                       **({"page_url": "p"} if t == "Page" else {})}
                      for n, t in enumerate(("Page", "Assignment", "Quiz", "Discussion"))]})
    build(bad)
    assert not [p for p, form in forms if "/items/" in p]
    build(good)
    assert len([p for p, form in forms if "/items/" in p and form["module_item[published]"] == "true"]) == 4


def test_a_page_added_in_this_run_can_be_linked_to():
    lists = {k: list(v) for k, v in LISTS.items()}
    lists["/courses/30/pages"].append({"url": "new", "page_id": 9, "title": "New"})
    matcher = ml.Matcher(lists.get, M, B)
    assert ml.rewrite("/courses/30/pages/new", M, B, matcher)[1]
    lists["/courses/31/pages"].append({"url": "new-3", "page_id": 10, "title": "New"})
    matcher.added()
    assert ml.rewrite("/courses/30/pages/new", M, B, matcher) == ("/courses/31/pages/new-3", [])
