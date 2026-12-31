"""Unpublish and publish chosen items in the Blueprint (blueprint_publish, #1128), and leave
hidden work unpublished when the Blueprint is updated or copied to."""
from __future__ import annotations

import json
import re

import pytest
from test_blueprint_copy_1122 import B, M, FakeCanvas, Resp, bc
from test_blueprint_copy_1122 import canvas as copied  # noqa: F401
from test_blueprint_copy_1122 import go as copy_go
from test_master_links_1122 import bs, folder  # noqa: F401

import _assign_to_limit as limit
import blueprint_publish as bp

KIND = {"Assignment": "assignments", "Quiz": "quizzes", "Page": "pages", "Discussion": "discussion_topics"}


class Canvas(FakeCanvas):
    stuck = False         # the module's entry doesn't follow its item
    loses_limit = False   # saving assigns it to everyone
    ignores = False       # answers OK, changes nothing

    def __call__(self, method, url, *, json=None, **kw):
        if method == "PUT" and self.ignores:
            return Resp({})
        got = super().__call__(method, url, json=json, **kw)
        if method == "PUT" and self.loses_limit:
            for kind in KIND.values():
                for item in self.c[B][kind]:
                    item["only_visible_to_overrides"] = False
        if method == "GET" and url.split("?")[0].endswith("/items"):
            course = int(url.split("/courses/")[1].split("/")[0])
            for i in got.body:
                item = self.item(course, KIND[i["type"]], i.get("content_id") or i.get("page_url"))
                i["published"] = True if self.stuck else item["published"]
        return got


@pytest.fixture
def canvas(monkeypatch):
    fake = Canvas()
    for kind in KIND.values():
        for c in (M, B):
            fake.add(c, kind, f"Reserve {kind}", "Reserves", only_visible_to_overrides=True)
            fake.add(c, kind, f"Open {kind}", "Week 1")
    fake.guarded = []
    monkeypatch.setattr(bc._cr, "request", lambda method, url, **kw: fake(method, url, **kw))
    monkeypatch.setattr(bp.guard, "enforce", lambda **kw: fake.guarded.append(kw))
    monkeypatch.setattr(bc, "BASE_URL", "https://canvas.test")
    monkeypatch.setattr(bc, "TOKEN", "t")
    monkeypatch.setenv("MASTER_COURSE_ID", str(M))
    monkeypatch.setenv("BLUEPRINT_COURSE_ID", str(B))
    return fake


def go(capsys, *args):
    assert bp.main(list(args)) == 0
    preview = capsys.readouterr().out
    code = re.search(r"--plan (\w+)", preview)
    if not code:
        return 0, preview, ""
    rc = bp.main([*args, "--apply", "--plan", code[1]])
    out = capsys.readouterr()
    return rc, preview, out.out + out.err


def state(fake):
    return {i.get("title") or i.get("name"): (i["published"], i["only_visible_to_overrides"])
            for kind in KIND.values() for i in fake.c[B][kind]}


def test_every_item_assigned_to_no_one_is_unpublished_then_published(canvas, capsys):
    rc, preview, report = go(capsys, "--unpublish", "--assigned-to-no-one")
    assert rc == 0 and "4 item(s) to unpublish" in preview and "4 of 4 item(s) are unpublished" in report
    assert all(s == ((False, True) if t.startswith("Reserve") else (True, False)) for t, s in state(canvas).items())
    canvas.sent.clear()
    assert "Nothing to change" in go(capsys, "--unpublish", "--assigned-to-no-one")[1] and not canvas.sent
    rc, preview, report = go(capsys, "--publish", "--assigned-to-no-one")
    assert rc == 0 and "EVERY Course Section" in preview and "4 of 4 item(s) are published" in report
    assert all(s == (True, t.startswith("Reserve")) for t, s in state(canvas).items())


def test_a_hidden_quiz_is_sent_with_its_limit(canvas, capsys):
    go(capsys, "--unpublish", "--title", "Reserve quizzes")
    assert [body for _, _, body in canvas.sent] == [{"quiz": {"published": False, "only_visible_to_overrides": True}}]


def test_a_preview_changes_nothing_and_only_reads(canvas, capsys):
    assert bp.main(["--unpublish", "--assigned-to-no-one"]) == 0
    assert not canvas.sent and {g["mode"] for g in canvas.guarded} == {"read", "preview"}
    go(capsys, "--unpublish", "--title", "Open pages")
    assert [(g["course_id"], g["allow_override"]) for g in canvas.guarded if g["mode"] == "write"] == [(str(B), False)]


@pytest.mark.parametrize("change, why", [
    ({"has_submitted_submissions": True}, "it has student work"),
    ({"unpublishable": False}, "Canvas doesn't allow it"),
    ({"front_page": True}, "it's the home page"),
])
def test_what_cant_be_unpublished_is_left(canvas, capsys, change, why):
    canvas.titled(B, "assignments", "Reserve assignments")[0].update(change)
    rc, preview, _ = go(capsys, "--unpublish", "--assigned-to-no-one")
    assert rc == 0 and f"Reserve assignments (assignment): {why}" in preview
    assert state(canvas)["Reserve assignments"] == (True, True) and state(canvas)["Reserve pages"] == (False, True)


def test_the_preview_warns_what_the_next_update_publishes_again(canvas, capsys):
    preview = go(capsys, "--unpublish", "--title", "Open pages", "--title", "Reserve pages")[1]
    again = preview.split("publishes these again:")[1]
    assert "Open pages" in again and "Reserve pages" not in again


def test_publishing_all_leaves_what_the_master_has_unpublished(canvas, capsys):
    go(capsys, "--unpublish", "--assigned-to-no-one")
    canvas.titled(M, "pages", "Reserve pages")[0]["published"] = False
    preview = go(capsys, "--publish", "--assigned-to-no-one")[1]
    assert "Reserve pages (page): it isn't published in the Master either" in preview
    assert state(canvas)["Reserve pages"] == (False, True)
    assert go(capsys, "--publish", "--title", "Reserve pages")[0] == 0
    assert state(canvas)["Reserve pages"] == (True, True)


@pytest.mark.parametrize("flag, why", [
    ("ignores", "it's still published"), ("stuck", "shows as published in module 'Reserves'"),
    ("loses_limit", "assigned to EVERYONE now")])
def test_what_canvas_didnt_do_is_reported(canvas, capsys, flag, why):
    setattr(canvas, flag, True)
    rc, _, report = go(capsys, "--unpublish", "--title", "Reserve quizzes")
    assert rc == 1 and "Not done: Reserve quizzes (quiz)" in report and why in report


def test_when_it_cant_be_read_back_its_unsure(canvas, capsys, monkeypatch):
    real = bp._change
    monkeypatch.setattr(bp, "_change", lambda *a: (real(*a), setattr(canvas, "broken", "quizzes"))[0])
    rc, _, report = go(capsys, "--unpublish", "--title", "Reserve quizzes")
    assert rc == 1 and "Unsure" in report


def test_it_stops_on_a_wrong_title_a_failed_read_or_a_changed_course(canvas, capsys):
    assert bp.main(["--unpublish", "--title", "Nope"]) == 2
    canvas.add(B, "pages", "Open quizzes")
    assert bp.main(["--unpublish", "--title", "Open quizzes"]) == 2
    canvas.broken = "pages"
    assert bp.main(["--unpublish", "--assigned-to-no-one"]) == 2
    canvas.broken = None
    capsys.readouterr()
    bp.main(["--unpublish", "--title", "Reserve pages"])
    code = re.search(r"--plan (\w+)", capsys.readouterr().out)[1]
    canvas.titled(B, "pages", "Reserve pages")[0]["only_visible_to_overrides"] = False
    assert bp.main(["--unpublish", "--title", "Reserve pages", "--apply", "--plan", code]) == 2 and not canvas.sent


# --- The two Blueprint tools leave it unpublished

@pytest.mark.parametrize("hidden", [True, False])
def test_an_update_leaves_hidden_work_unpublished(folder, monkeypatch, capsys, hidden):  # noqa: F811
    build, good, _ = folder
    rows = {"assignments": [{"id": 9, "published": False, "only_visible_to_overrides": hidden},
                            {"id": 70, "only_visible_to_overrides": hidden}],
            "quizzes": [{"id": 9, "published": False, "assignment_id": 70}],
            "discussion_topics": [{"id": 9, "published": False}], "pages": [{"url": "p", "published": False}]}
    lists = bs._read_list
    monkeypatch.setattr(bs, "_get", lambda path, **k: {"only_visible_to_overrides": hidden}
                        if path.endswith("date_details") else [])
    forms = []

    def read(path):
        found = lists(path)
        kind = path.rsplit("/", 1)[1]
        return [*rows[kind], *[r for r in found or [] if r.get("published") is None]] if path.startswith("/courses/31/") and kind in rows else found
    monkeypatch.setattr(bs, "_read_list", read)
    put = bs._put
    monkeypatch.setattr(bs, "_put", lambda path, payload=None, form=None:
                        forms.append((path, form)) or put(path, payload))
    for root, published in ((bs.MASTER_DIR, True), (bs.BLUEPRINT_DIR, False)):
        (root / "w1").mkdir()
        bs._save_json(root / "w1" / "_module.json", {
            "title": "W1", "canvas_id": 5, "published": True,
            "items": [{"title": t, "type": t, "module_item_id": n, "published": published, "content_id": 9,
                       **({"page_url": "p"} if t == "Page" else {})}
                      for n, t in enumerate(("Page", "Assignment", "Quiz", "Discussion"))]})
    sent = build(good)
    out = capsys.readouterr().out
    states = [json.loads(sent["/courses/31/pages/p"])["wiki_page"]["published"],
              json.loads(sent["/courses/31/assignments/9"])["assignment"]["published"],
              json.loads(sent["/courses/31/discussion_topics/9"])["published"]]
    assert states == [not hidden] * 3
    assert len([p for p, form in forms if "/items/" in p]) == (0 if hidden else 4)
    assert ("Left unpublished in the Blueprint" in out) is hidden


def test_an_unread_list_leaves_the_published_setting_out(folder, monkeypatch, capsys):  # noqa: F811
    build, good, _ = folder
    lists = bs._read_list
    monkeypatch.setattr(bs, "_read_list", lambda p: None if p == "/courses/31/pages" else lists(p))
    sent = build("plain text")
    assert "published" not in json.loads(sent["/courses/31/pages/p"])["wiki_page"]
    assert "p.html (published or not)" in capsys.readouterr().out


def test_kept_asks_once_per_list():
    asked = []
    kept = limit.Kept(lambda p: asked.append(p) or [{"id": n, "published": True} for n in range(3)], None, 1)
    assert [kept.kept("assignments", n) for n in range(4)] == [False] * 3 + [None] and asked == ["/courses/1/assignments"]


def test_a_copy_leaves_hidden_work_unpublished(copied, capsys):  # noqa: F811
    for c in (M, B):
        copied.titled(c, "assignments", "Essay")[0]["only_visible_to_overrides"] = True
    copied.titled(B, "assignments", "Essay")[0]["published"] = False
    rc, preview, _ = copy_go(capsys, "--all-changed")
    assert rc == 0 and "left that way" in preview and "Nothing to copy" in preview
    copied.titled(M, "assignments", "Essay")[0]["points_possible"] = 9
    rc, _, report = copy_go(capsys, "--title", "Essay")
    essay = copied.titled(B, "assignments", "Essay")[0]
    assert rc == 0 and (essay["points_possible"], essay["published"], essay["only_visible_to_overrides"]) == (9, False, True), report


@pytest.mark.parametrize("hidden", [True, False, None])
def test_a_page_the_folder_doesnt_know_yet_isnt_published_either(folder, monkeypatch, capsys, hidden):  # noqa: F811
    """Added by a copy since the last refresh: the update finds it by title. And the items after
    it are still updated."""
    build, _, _ = folder
    lists, sent = bs._read_list, []
    monkeypatch.setattr(bs, "_get", lambda path, **k: {"only_visible_to_overrides": hidden}
                        if path.endswith("date_details") else [{"id": 5, "name": "W1"}] if path.endswith("/modules") else [])
    monkeypatch.setattr(bs, "_read_list", lambda p: (None if hidden is None else lists(p) + [
        {"url": "new", "title": "New", "published": False}]) if p == "/courses/31/pages" else lists(p))
    monkeypatch.setattr(bs, "upsert_page", lambda *a, **k: sent.append(a[5]) or ("new", "updated"))
    monkeypatch.setattr(bs, "page_in_module", lambda *a, **k: True)
    for root in (bs.MASTER_DIR, bs.BLUEPRINT_DIR):
        (root / "w1").mkdir()
        bs._save_json(root / "w1" / "_module.json", {"title": "W1", "canvas_id": 5, "published": True, "items": []})
    new = bs.MASTER_DIR / "w1" / "new.html"
    new.write_text("new")
    save = bs._save_json

    def first(path, data):
        if path == bs.MASTER_INDEX:
            data = {**data, "files": {str(new): {"type": "Page", "title": "New", "module_slug": "w1"}, **data["files"]}}
        save(path, data)
    monkeypatch.setattr(bs, "_save_json", first)
    after = build("no link")
    out = capsys.readouterr().out
    assert sent == ([] if hidden is None else [not hidden]) and "/courses/31/assignments/9" in after
    assert ("Left unpublished in the Blueprint" in out) is bool(hidden)


def test_it_stops_when_canvas_stops_answering(canvas, capsys, monkeypatch):
    tried = []
    monkeypatch.setattr(bp, "_change", lambda c, kind, i, p: tried.append(kind) or "Unsure, no answer")
    rc, _, report = go(capsys, "--unpublish", "--assigned-to-no-one")
    assert rc == 1 and len(tried) == 3 and "Not tried, because Canvas stopped answering" in report


def test_a_stopped_copy_names_what_was_kept_unpublished(copied, capsys):  # noqa: F811
    essay = copied.titled(B, "assignments", "Essay")[0]
    essay.update(published=False, only_visible_to_overrides=True, points_possible=9)
    real = copied.run_copy
    copied.run_copy = lambda select: (real(select), setattr(copied, "broken", "asset_id_mapping"))
    rc, _, report = copy_go(capsys, "--title", "Essay")
    assert rc == 1 and "assigned to EVERYONE in the Blueprint: Essay" in report
