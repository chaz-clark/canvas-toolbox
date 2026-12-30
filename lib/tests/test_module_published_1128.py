"""A module's published state reaches the Blueprint and a second course, and only the module's
(L2, #1128)."""
from __future__ import annotations

import pytest
from test_master_links_1122 import bs, folder  # noqa: F401

import _module_state as ms


@pytest.fixture
def update(folder, monkeypatch, capsys):  # noqa: F811
    """Runs the Blueprint update with one module; `module` is Canvas's own."""
    build, good, _ = folder
    lists, put, sent = bs._read_list, bs._put, []

    def run(master: bool, module: dict, obeys=True, readable=True, others=()):
        monkeypatch.setattr(bs, "_read_list", lambda p: [module, *others] if p == "/courses/31/modules" else lists(p))
        monkeypatch.setattr(bs, "_get", lambda p, **k: (module if readable else None)
                            if p == "/courses/31/modules/5" else [])

        def _put(path, payload=None, form=None):
            if path == "/courses/31/modules/5":
                sent.append(form)
                if obeys:
                    module["published"] = form["module[published]"] == "true"
                return {"id": 5}
            return put(path, payload)
        monkeypatch.setattr(bs, "_put", _put)
        for root in (bs.MASTER_DIR, bs.BLUEPRINT_DIR):
            (root / "w1").mkdir()
            bs._save_json(root / "w1" / "_module.json", {"title": "W1", "canvas_id": 5, "published": master, "items": []})
        build("no link")
        return sent, capsys.readouterr().out
    return run


@pytest.mark.parametrize("master", [True, False])
def test_it_is_changed_without_its_items(update, master):
    sent, out = update(master, {"id": 5, "published": not master})
    assert sent == [{"module[published]": str(master).lower(), "module[skip_content_tags]": "true"}]
    assert "→ Done" in out and "0 not done" in out


def test_nothing_is_sent_when_its_already_so(update):
    sent, out = update(False, {"id": 5, "published": False})
    assert sent == [] and "W1: already unpublished" in out


def test_an_ignored_change_is_not_done(update):
    _, out = update(False, {"id": 5, "published": True}, obeys=False)
    assert "Not done: Canvas answered OK, but didn't change it" in out and "1 not done" in out


def test_one_that_cant_be_read_back_is_not_reported_as_done(update):
    _, out = update(False, {"id": 5, "published": True}, readable=False)
    assert "Unsure: it couldn't be read back" in out and "0 not done, 1 unsure" in out


def test_a_module_without_the_field_is_never_taken_as_right():
    assert ms.problem({"id": 5}, True) and ms.problem(None, False)
    assert ms.problem({"published": True}, True) == ""


def test_with_two_modules_of_that_title_neither_is_changed(update):
    sent, out = update(False, {"id": 5, "name": "W1", "published": True}, others=[{"id": 6, "name": "W1", "published": True}])
    assert sent == [] and "W1: the Blueprint has 2 modules with this title" in out and "1 not done" in out


def test_a_renamed_modules_old_folder_never_catches_another_module(update, monkeypatch):
    """#1127: after a rename and a refresh, the Blueprint copy holds the module under both titles.
    The Master's new "W1" isn't it."""
    monkeypatch.setattr(bs, "_copied_modules", lambda: {})
    (bs.BLUEPRINT_DIR / "w1-start").mkdir()
    bs._save_json(bs.BLUEPRINT_DIR / "w1-start" / "_module.json", {"title": "W1: Start", "canvas_id": 5, "items": []})
    sent, out = update(False, {"id": 5, "name": "W1: Start", "published": True})
    assert sent == [] and "SKIP module (it isn't in the Blueprint" in out


def test_two_master_modules_with_nearly_one_title_change_nothing(update):
    """#961: each has its own folder now, and both would match the Blueprint's one."""
    bs_dir = bs.MASTER_DIR / "w1-2"
    bs_dir.mkdir()
    bs._save_json(bs_dir / "_module.json", {"title": "W1!", "canvas_id": 6, "published": True, "items": []})
    sent, out = update(False, {"id": 5, "name": "W1", "published": True})
    assert sent == [] and out.count("the Master has another module whose title differs only") == 2
