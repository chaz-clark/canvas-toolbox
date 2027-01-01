"""How one planned change ended: done, not done or unsure (#1053).

`canvas_change_plan.py` starts a writer with CB_CHANGE_RESULT naming an empty file. The
writer says there how its change ended. One that stops without saying is not done if it
sent Canvas nothing, and unsure otherwise. A writer started any other way does nothing here.
"""
from __future__ import annotations

import atexit
import json
import os
from pathlib import Path

import _canvas_retry as _cr

ENV = "CB_CHANGE_RESULT"
LOOK = "CB_PLAN_LOOK"  # a file for what Canvas holds now, when only that is asked (#1054)
DONE, NOT_DONE, UNSURE = "done", "not_done", "unsure"

# Every reason a program can get, with the words for the instructor.
REASONS = {
    "already_in_canvas": "Canvas already had this version, so nothing was sent.",
    "needs_save": "It's in Canvas. Open the quiz there and click Save, so students get the new questions.",
    "left_unpublished": "It's in Canvas, but a quiz is still unpublished, so students can't see it.",
    "changed_in_canvas": "This item was changed in Canvas since your last refresh, so it was left alone.",
    "canvas_unreachable": "Canvas couldn't be read to check this item first, so nothing was sent.",
    "changed_since_plan": "What Canvas has for this item isn't what the plan was reviewed with. Look at it in Canvas, then update the plan and review it again.",
    "not_previewed": "This plan wasn't previewed on this computer while Canvas could be read. Preview it again first.",
    "item_not_found": "Canvas doesn't have exactly one item with that name.",
    "title_taken": "Canvas has a quiz with that title, but not with all of this plan's settings. Change them in Canvas, or rename or delete that quiz, then preview the plan again.",
    "already_published": "Students can already see this quiz, so a plan doesn't add questions to it.",
    "other_questions": "The quiz has questions that aren't in the file, or that differ from it, so nothing was added.",
    "kept_in_folder": "The course folder has this quiz's questions file. Update Canvas from that file instead.",
    "found_in_canvas": "Canvas didn't confirm it at first, but reading Canvas shows the change is there.",
    "not_in_canvas": "Canvas was read afterwards, and the change isn't there.",
    "invalid_value": "A value in the file can't be sent to Canvas.",
    "nothing_to_send": "The toolkit found nothing new to send in that file, so nothing was sent.",
    "partly_sent": "Only part of the change could be sent. Make the rest in Canvas.",
    "canvas_refused": "Canvas refused the change.",
    "canvas_busy": "Canvas was busy or couldn't be reached, so nothing was sent. Try again later.",
    "stopped_before_sending": "The toolkit stopped before sending anything to Canvas.",
    "could_not_start": "The change couldn't be started, so nothing was sent.",
    "asks_on_its_own": "Showing students something for the first time isn't part of the plan's yes. Ask about it in its own message, once the plan is done.",
    "waits_for_publishing": "It comes after a change that isn't part of the plan's yes. Ask about it once that one is done.",
    "not_tried": "An earlier change didn't finish, so this one wasn't tried.",
    "connection_dropped": "The connection to Canvas dropped, so the change may or may not be there. Check Canvas first.",
    "partly_landed": "Part of the change reached Canvas, but not all of it. Check Canvas first.",
    "not_confirmed": "Something was sent, but Canvas didn't confirm all of it. Check Canvas first.",
    "no_report": "The toolkit stopped without saying whether Canvas has the change. Check Canvas first.",
}

_said = False


def asked() -> bool:
    return bool(os.environ.get(ENV))


def say(result: str, reason: str | None = None) -> None:
    """Tell the plan runner, if one started this. The first answer stands."""
    global _said
    target = os.environ.get(ENV)
    if not target or _said:
        return
    if result not in (DONE, NOT_DONE, UNSURE) or (reason is not None and reason not in REASONS):
        raise ValueError(f"unknown result {result!r} or reason {reason!r}")
    Path(target).write_text(json.dumps({"result": result, "reason": reason}), encoding="utf-8")
    _said = True


def say_not_landed() -> None:
    """Canvas took nothing: refused, or busy. Otherwise what landed decides, at exit."""
    if not (_cr.WRITES["landed"] or _cr.WRITES["unsure"]):
        say(NOT_DONE, "canvas_busy" if _cr.WRITES["busy"] else "canvas_refused")


def looking() -> bool:
    return bool(os.environ.get(LOOK))


def saw(items: dict) -> None:
    """What Canvas holds now for each thing asked about, for the plan runner."""
    if os.environ.get(LOOK):
        Path(os.environ[LOOK]).write_text(json.dumps(items), encoding="utf-8")


def read(path: Path) -> tuple[str, str | None]:
    """What the writer said; unsure when it said nothing that can be used."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        result, reason = data["result"], data["reason"]
    except (OSError, ValueError, KeyError, TypeError):
        return UNSURE, "no_report"
    if result not in (DONE, NOT_DONE, UNSURE) or (reason is not None and reason not in REASONS):
        return UNSURE, "no_report"
    return result, reason


def _at_exit() -> None:
    if _cr.WRITES["unsure"]:
        say(UNSURE, "connection_dropped")
    elif _cr.WRITES["landed"]:
        say(UNSURE, "partly_landed")
    else:
        say(NOT_DONE, "stopped_before_sending")


if asked():
    atexit.register(_at_exit)
