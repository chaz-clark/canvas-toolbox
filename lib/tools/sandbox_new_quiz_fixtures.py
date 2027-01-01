#!/usr/bin/env python3
"""Seed or remove a populated New Quiz fixture in --course-id (default: CANVAS_SANDBOX_ID).

The fixture is unpublished, contains no student data, and is intentionally
marked so it can be identified in Canvas. It exercises common QuestionItem
payloads for sync development. Use --teardown with the printed quiz id when
the fixture is no longer needed.

Without --apply --yes it lists what the run would do. Seeding looks for a fixture quiz by its
title first and never makes a second one. --teardown and --publish only take a quiz with the
fixture's title. Exit codes: 0 done, already there, or a plan shown; 1 Canvas refused, or the
fixture quiz there is incomplete; 2 a setting or option is missing.
"""
from __future__ import annotations

import argparse
from _write_flag import add_write_flag  # #585: flags that change Canvas
import sys
from datetime import datetime, timezone
from uuid import uuid4

import requests
import _everyone_card  # #894: assignment reads get the Everyone card (L39)
_everyone_card.install()

from new_quiz_crud_probe import (
    BASE_URL,
    PREFIX,
    SANDBOX_ID,
    TIMEOUT,
    _delete,
    _get_list,
    _get_quiz,
    _headers,
    _json_response,
    _url,
)
import canvas_course_guard as guard
from __toolbox_version__ import __version__


def _item(position: int, title: str, entry: dict, points: int = 1) -> dict:
    return {
        "item": {
            "entry_type": "Item",
            "points_possible": points,
            "position": position,
            "entry": entry,
        }
    }


def _fixtures() -> list[dict]:
    choice_ids = [str(uuid4()) for _ in range(3)]
    multi_answer_ids = [str(uuid4()) for _ in range(3)]
    matching_question_id = str(uuid4())
    categorization_ids = {name: str(uuid4()) for name in ("cat_a", "cat_b", "item_1", "item_2")}
    ordering_ids = [str(uuid4()) for _ in range(3)]
    blank_id = str(uuid4())
    return [
        _item(1, "True/false fixture", {
            "title": "True/false fixture",
            "item_body": "<p>New Quiz API fixtures can be synchronized.</p>",
            "calculator_type": "none",
            "interaction_type_slug": "true-false",
            "interaction_data": {"true_choice": "True", "false_choice": "False"},
            "scoring_data": {"value": True},
            "scoring_algorithm": "Equivalence",
        }),
        _item(2, "Choice fixture", {
            "title": "Choice fixture",
            "item_body": "<p>Which API namespace serves New Quizzes?</p>",
            "calculator_type": "none",
            "interaction_type_slug": "choice",
            "interaction_data": {"choices": [
                {"id": choice_ids[0], "position": 1, "itemBody": "<p>/api/quiz/v1</p>"},
                {"id": choice_ids[1], "position": 2, "itemBody": "<p>/api/v1 only</p>"},
                {"id": choice_ids[2], "position": 3, "itemBody": "<p>/api/lti/v9</p>"},
            ]},
            "properties": {"shuffle_rules": {"choices": {"to_lock": [], "shuffled": False}}},
            "scoring_data": {"value": choice_ids[0]},
            "scoring_algorithm": "Equivalence",
        }),
        _item(3, "Essay fixture", {
            "title": "Essay fixture",
            "item_body": "<p>Describe one safe use for the New Quiz API.</p>",
            "calculator_type": "none",
            "interaction_type_slug": "essay",
            "interaction_data": {
                "rce": True, "essay": None, "word_count": True,
                "file_upload": False, "spell_check": True,
                "word_limit_max": "250", "word_limit_min": "0",
                "word_limit_enabled": True,
            },
            "properties": {},
            "scoring_data": {"value": "Fixture grading note"},
            "scoring_algorithm": "None",
        }),
        _item(4, "Numeric fixture", {
            "title": "Numeric fixture",
            "item_body": "<p>What is the documented probe point value?</p>",
            "calculator_type": "basic",
            "interaction_type_slug": "numeric",
            "interaction_data": {},
            "properties": {},
            "scoring_data": {"value": [{"id": "1", "type": "exactResponse", "value": "1"}]},
            "scoring_algorithm": "Numeric",
        }),
        _item(5, "Multi-answer fixture", {
            "title": "Multi-answer fixture",
            "item_body": "<p>Select all prime numbers.</p>",
            "calculator_type": "none",
            "interaction_type_slug": "multi-answer",
            "interaction_data": {"choices": [
                {"id": multi_answer_ids[0], "position": 1, "item_body": "<p>2</p>"},
                {"id": multi_answer_ids[1], "position": 2, "item_body": "<p>4</p>"},
                {"id": multi_answer_ids[2], "position": 3, "item_body": "<p>5</p>"},
            ]},
            "properties": {"shuffle_rules": {"choices": {"to_lock": [], "shuffled": False}}},
            "scoring_data": {"value": [multi_answer_ids[0], multi_answer_ids[2]]},
            "scoring_algorithm": "AllOrNothing",
        }),
        _item(6, "Matching fixture", {
            "title": "Matching fixture",
            "item_body": "<p>Match the API namespace to its purpose.</p>",
            "calculator_type": "none",
            "interaction_type_slug": "matching",
            "interaction_data": {
                "answers": ["Quiz engine", "Gradebook", "Distractor"],
                "questions": [{"id": matching_question_id, "item_body": "/api/quiz/v1"}],
            },
            "properties": {"shuffle_rules": {"questions": {"shuffled": True}}},
            "scoring_data": {
                "value": {matching_question_id: "Quiz engine"},
                "edit_data": {"matches": [], "distractors": ["Distractor"]},
            },
            "scoring_algorithm": "DeepEquals",
        }),
        _item(7, "Categorization fixture", {
            "title": "Categorization fixture",
            "item_body": "<p>Sort each term into its category.</p>",
            "calculator_type": "none",
            "interaction_type_slug": "categorization",
            "interaction_data": {
                "categories": {
                    categorization_ids["cat_a"]: {"id": categorization_ids["cat_a"], "item_body": "Category A"},
                    categorization_ids["cat_b"]: {"id": categorization_ids["cat_b"], "item_body": "Category B"},
                },
                "distractors": {
                    categorization_ids["item_1"]: {"id": categorization_ids["item_1"], "item_body": "Item 1"},
                    categorization_ids["item_2"]: {"id": categorization_ids["item_2"], "item_body": "Item 2"},
                },
                "category_order": [categorization_ids["cat_a"], categorization_ids["cat_b"]],
            },
            "properties": {"shuffle_rules": {"questions": {"shuffled": False}}},
            "scoring_data": {
                "value": [
                    {"id": categorization_ids["cat_a"],
                     "scoring_data": {"value": [categorization_ids["item_1"]]},
                     "scoring_algorithm": "AllOrNothing"},
                    {"id": categorization_ids["cat_b"],
                     "scoring_data": {"value": [categorization_ids["item_2"]]},
                     "scoring_algorithm": "AllOrNothing"},
                ],
                "score_method": "all_or_nothing",
            },
            "scoring_algorithm": "Categorization",
        }),
        _item(8, "Ordering fixture", {
            "title": "Ordering fixture",
            "item_body": "<p>Order the sync steps.</p>",
            "calculator_type": "none",
            "interaction_type_slug": "ordering",
            "interaction_data": {
                "choices": {
                    ordering_ids[0]: {"id": ordering_ids[0], "item_body": "<p>Pull</p>"},
                    ordering_ids[1]: {"id": ordering_ids[1], "item_body": "<p>Edit</p>"},
                    ordering_ids[2]: {"id": ordering_ids[2], "item_body": "<p>Push</p>"},
                }
            },
            "properties": {"top_label": "first", "bottom_label": "last", "shuffle_rules": None,
                           "include_labels": True, "display_answers_paragraph": False},
            "scoring_data": {"value": ordering_ids},
            "scoring_algorithm": "DeepEquals",
        }),
        _item(9, "Rich fill-in-blank fixture", {
            # Canvas parses backtick-delimited spans in item_body into blanks by
            # position, then rewrites item_body to a <span id="blank_<uuid>"> on
            # readback — sandbox-confirmed 2026-09-23 (issue #364).
            "title": "Rich fill-in-blank fixture",
            "item_body": "<p>The capital of France is `Paris`.</p>",
            "calculator_type": "none",
            "interaction_type_slug": "rich-fill-blank",
            "interaction_data": {
                "blanks": [{"id": blank_id, "answer_type": "openEntry"}],
            },
            "properties": {},
            "scoring_data": {
                "value": [
                    {"id": blank_id,
                     "scoring_data": {"value": "Paris", "blank_text": "Paris",
                                      "ignore_case": True, "edit_distance": 1},
                     "scoring_algorithm": "TextCloseEnough"},
                ],
                "working_item_body": "<p>The capital of France is `Paris`.</p>",
            },
            "scoring_algorithm": "MultipleMethods",
        }),
        _item(10, "File upload fixture", {
            "title": "File upload fixture",
            "item_body": "<p>Upload your submission.</p>",
            "calculator_type": "none",
            "interaction_type_slug": "file-upload",
            "interaction_data": {"files_count": "1", "restrict_count": False},
            "properties": {},
            "scoring_data": {"value": ""},
            "scoring_algorithm": "None",
        }),
        _item(11, "Formula fixture", {
            "title": "Formula fixture",
            "item_body": "<p>Compute 2 + y.</p>",
            "calculator_type": "basic",
            "interaction_type_slug": "formula",
            "interaction_data": {},
            "properties": {},
            "scoring_data": {
                "value": {
                    "formula": "2 + y",
                    "numeric": {"type": "marginOfError", "margin": "0", "margin_type": "absolute"},
                    "variables": [{"max": "100", "min": "-100", "name": "y", "precision": 0}],
                    "answer_count": "3",
                    "generated_solutions": [{"inputs": [{"name": "y", "value": "-95"}], "output": "-93"}],
                }
            },
            "scoring_algorithm": "Numeric",
        }),
        _item(12, "Hot spot fixture", {
            # image_url is a placeholder, not a real uploaded media asset — the
            # media_upload_url presign flow (canvas_api_lessons_learned.md L29) is
            # not yet wired into this fixture set.
            "title": "Hot spot fixture",
            "item_body": "<p>Click the sync button.</p>",
            "calculator_type": "none",
            "interaction_type_slug": "hot-spot",
            "interaction_data": {"image_url": "https://via.placeholder.com/400x300.png"},
            "properties": {},
            "scoring_data": {"value": {"type": "oval",
                                        "coordinates": [{"x": 0.1, "y": 0.2}, {"x": 0.9, "y": 0.5}]}},
            "scoring_algorithm": "HotSpot",
        }),
    ]


def _items(course_id: str, quiz_id: int) -> list:
    return _get_list(_url(course_id, f"/{quiz_id}/items?per_page=100"), "LIST fixture items")


def _fixture_quiz(course_id: str, quiz_id: int) -> dict:
    """The quiz, if it's one of these fixtures: a wrong number mustn't delete a real quiz."""
    quiz = _get_quiz(course_id, quiz_id)
    if not str(quiz.get("title") or "").startswith(PREFIX):
        raise RuntimeError(f"quiz {quiz_id} ({quiz.get('title')!r}) isn't a fixture: its title doesn't "
                           f"start with {PREFIX!r}. Nothing was changed")
    return quiz


def _already_there(course_id: str) -> int | None:
    """The exit code when the course already has the fixture quiz; None when it doesn't."""
    found = [q for q in _get_list(_url(course_id, "?per_page=100"), "LIST quizzes")
             if str(q.get("title") or "").startswith(f"{PREFIX} matrix")]
    code = 0 if found else None
    for quiz in found:
        have, want = len(_items(course_id, quiz["id"])), len(_fixtures())
        print(f"SKIP quiz {quiz['title']}: it's already in course {course_id} (quiz {quiz['id']}, "
              f"{have} of {want} questions)")
        if have < want:
            print(f"  A run was cut off. Remove it with --teardown --quiz-id {quiz['id']}, then seed again.")
            code = 1
    return code


def show_plan(course_id: str, args) -> int:
    print(f"A run would do this in course {course_id}:")
    if args.teardown or args.publish:
        title = _fixture_quiz(course_id, args.quiz_id)["title"]
        if args.publish and not args.teardown:
            print(f"  UPDATE quiz {title} (published)")
            return 0
        for item in _items(course_id, args.quiz_id):
            print(f"  DELETE question {item.get('entry', {}).get('title', '<untitled>')}")
        print(f"  DELETE quiz {title}")
        return 0
    there = _already_there(course_id)
    if there is None:
        print(f"  CREATE quiz {PREFIX} matrix <date and time> (unpublished)")
        for fixture in _fixtures():
            print(f"  CREATE question {fixture['item']['entry']['title']}")
    return there or 0


def seed(course_id: str) -> int:
    there = _already_there(course_id)
    if there is not None:
        return there
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    title = f"{PREFIX} matrix {timestamp}"
    quiz_response = requests.post(
        _url(course_id),
        headers={"Authorization": _headers()["Authorization"],
                 "Content-Type": "application/x-www-form-urlencoded"},
        data={
            "quiz[title]": title,
            "quiz[points_possible]": "12",
            "quiz[grading_type]": "points",
            "quiz[instructions]": "Automated unpublished fixture; do not publish.",
            "quiz[quiz_settings][calculator_type]": "none",
            "quiz[quiz_settings][has_time_limit]": "false",
        },
        timeout=TIMEOUT,
    )
    quiz = _json_response(quiz_response, "CREATE fixture quiz")
    quiz_id = int(quiz["id"])
    print(f"✓ created unpublished fixture quiz {quiz_id}: {title}")
    created = []
    try:
        for fixture in _fixtures():
            response = requests.post(
                _url(course_id, f"/{quiz_id}/items"),
                headers=_headers(), json=fixture, timeout=TIMEOUT,
            )
            item = _json_response(response, "CREATE fixture item")
            created.append(item["id"])
            print(f"  ✓ item {item['id']}: {item.get('entry', {}).get('title', '<untitled>')}")
    except Exception:
        for item_id in created:
            _delete(_url(course_id, f"/{quiz_id}/items/{item_id}"), "cleanup fixture item")
        _delete(_url(course_id, f"/{quiz_id}"), "cleanup fixture quiz")
        raise
    print(f"Fixture ready. Preserve quiz id {quiz_id} for sync testing; teardown with --teardown --quiz-id {quiz_id}.")
    return 0


def teardown(course_id: str, quiz_id: int) -> int:
    _fixture_quiz(course_id, quiz_id)
    for item in _items(course_id, quiz_id):
        _delete(_url(course_id, f"/{quiz_id}/items/{item['id']}"), "DELETE fixture item")
    _delete(_url(course_id, f"/{quiz_id}"), "DELETE fixture quiz")
    print(f"✓ removed fixture quiz {quiz_id}")
    return 0


def publish(course_id: str, quiz_id: int) -> int:
    """Publish the fixture's Canvas assignment shell for Test Student use."""
    _fixture_quiz(course_id, quiz_id)
    response = requests.put(
        f"{BASE_URL}/api/v1/courses/{course_id}/assignments/{quiz_id}",
        headers={"Authorization": _headers()["Authorization"],
                 "Content-Type": "application/x-www-form-urlencoded"},
        data={"assignment[published]": "true"},
        timeout=TIMEOUT,
    )
    result = _json_response(response, "PUBLISH fixture assignment")
    if result.get("published") is not True:
        raise RuntimeError("Canvas did not verify the fixture as published")
    print(f"✓ published fixture quiz {quiz_id} for Test Student validation")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    add_write_flag(parser, "--apply", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--teardown", action="store_true")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--quiz-id", type=int)
    parser.add_argument("--course-id", default=SANDBOX_ID,
                        help="the course to work in (default: CANVAS_SANDBOX_ID)")
    args = parser.parse_args()
    course_id = args.course_id.strip()
    if not BASE_URL or not course_id:
        print("ERROR: CANVAS_BASE_URL and --course-id or CANVAS_SANDBOX_ID are required")
        return 2
    if args.teardown and not args.quiz_id:
        print("ERROR: --teardown requires --quiz-id")
        return 2
    if args.publish and not args.quiz_id:
        print("ERROR: --publish requires --quiz-id")
        return 2
    going = args.apply and args.yes
    guard.enforce(BASE_URL, _headers(), course_id, mode="write" if going else "preview",
                  label="New Quiz fixture target")
    try:
        if not going:
            code = show_plan(course_id, args)
            print("DRY RUN: nothing was changed; pass --apply --yes to do it")
            return code
        if args.teardown:
            return teardown(course_id, args.quiz_id)
        if args.publish:
            return publish(course_id, args.quiz_id)
        return seed(course_id)
    except (requests.RequestException, RuntimeError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
