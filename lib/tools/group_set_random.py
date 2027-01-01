#!/usr/bin/env python3
"""
group_set_random.py — make a group set and split the class into random groups, or add
students who have no group yet to an existing set (#1173).

WHAT IT DOES
  - New set (`--name` with `--size` or `--groups`): makes the group set and its groups, and puts
    every active student in one at random. `--size` is the most a group can have; group sizes
    stay within one of each other (23 students, `--size 5`: three groups of 5, two of 4).
  - `--apart-from "<group set>"` (repeat for more): keeps students who were in a group together
    in those sets apart as far as it can, and says how many pairs still repeat.
  - Late students (`--name "<existing set>" --add-unplaced`): puts active students without a
    group in the smallest groups with room. `--size` is then the most a group may grow to;
    without it, the preview says when the biggest group grows.

WHAT IT NEVER DOES
  Move or remove a student who is already in a group, or change a set that exists other than
  by adding students without a group. To shuffle again, make a new set. It doesn't add to a set
  where students still sign themselves up: Canvas would move one who signed up meanwhile.

FERPA
  Counts only. Canvas's answers hold student names; this keeps only numeric ids in memory and
  prints neither.

PREVIEW FIRST
  Without `--apply` nothing is changed. The preview prints a code, and `--apply` needs it
  (`--preview-code`): it makes the same groups, and stops if the class or the groups changed
  since, so what's made is what the preview counted.

Usage:
  uv run python lib/tools/group_set_random.py --list
  uv run python lib/tools/group_set_random.py --name "Review 2 groups" --size 5
  uv run python lib/tools/group_set_random.py --name "Review 2 groups" --size 5 \\
      --apart-from "Review 1 groups" --preview-code 4821-3fa9 --apply
  uv run python lib/tools/group_set_random.py --name "Review 2 groups" --add-unplaced

Exit codes: 0 preview, nothing to do, or every student placed and read back · 1 some weren't
(full groups included), or Canvas couldn't be read · 2 a wrong option or setting, or the preview
no longer fits
"""
from __future__ import annotations

import argparse
import hashlib
import os
import random
import re
import sys
from collections import Counter
from itertools import combinations

import requests

import _canvas_retry as _cr  # retry through a dropped connection (#445)
import canvas_course_guard as guard
import peer_review_assign as pra  # its Canvas reads, and the list of group sets
from __toolbox_version__ import __version__
from _env_loader import force_utf8_console
from _write_flag import add_write_flag  # #585: flags that change Canvas

Past = Counter  # (smaller id, larger id) -> how many earlier groups they shared


class Stop(Exception):
    """Why the run ends here, in plain words; `code` is the exit code."""

    def __init__(self, why: str, code: int = 1):
        super().__init__(why)
        self.code = code


# --- planning (pure: ids only, never names) ------------------------------------------

def group_sizes(students: int, size: int | None, groups: int | None) -> list[int]:
    """How many students each group gets: within one of each other, never over `size`."""
    count = groups or -(-students // (size or 1))
    each, more = divmod(students, count)
    return [each + (n < more) for n in range(count)]


def past_pairs(earlier: list[list[int]]) -> Past:
    return Counter(pair for members in earlier for pair in combinations(sorted(set(members)), 2))


def repeats(groups: list[list[int]], past: Past) -> int:
    """Pairs in these groups that were already in a group together."""
    return sum(1 for members in groups for pair in combinations(sorted(members), 2) if past.get(pair))


def _met(student: int, others: list[int], past: Past) -> int:
    return sum(past.get((min(student, o), max(student, o)), 0) for o in others if o != student)


def _improve(groups: list[list[int]], past: Past, budget: int) -> int:
    """Swap two students while that parts past groupmates. Returns what's left of `budget`, a
    count of comparisons and not a time, so that the same seed always gives the same groups."""
    better = True
    while better:
        better = False
        for a, b in combinations(range(len(groups)), 2):
            for i in range(len(groups[a])):
                for j in range(len(groups[b])):
                    budget -= len(groups[a]) + len(groups[b])
                    if budget < 0:
                        return budget
                    x, y = groups[a][i], groups[b][j]
                    rest_a, rest_b = groups[a][:i] + groups[a][i + 1:], groups[b][:j] + groups[b][j + 1:]
                    if (_met(y, rest_a, past) + _met(x, rest_b, past)
                            < _met(x, rest_a, past) + _met(y, rest_b, past)):
                        groups[a][i], groups[b][j], better = y, x, True
    return budget


def split(students: list[int], sizes: list[int], past: Past, seed: int, tries: int = 12,
          budget: int = 15_000_000) -> list[list[int]]:
    """Random groups of these sizes. With past pairs, the best of a few random starts, each
    improved by swapping two students while that helps. The same seed gives the same groups."""
    rng, best, fewest = random.Random(seed), [], None
    for _ in range(tries if past else 1):
        order = sorted(students)
        rng.shuffle(order)
        groups, at = [], 0
        for size in sizes:
            groups.append(order[at:at + size])
            at += size
        if past:
            budget = _improve(groups, past, budget)
        found = repeats(groups, past)
        if fewest is None or found < fewest:
            best, fewest = groups, found
        if not found or budget < 0:
            break
    return best


def top_up(unplaced: list[int], groups: dict[int, list[int]], limits: dict[int, int | None],
           past: Past, seed: int) -> dict[int, int]:
    """student -> group id: each goes to one of the smallest groups with room, the one with the
    fewest past groupmates. Nobody already placed moves. A student no group has room for is left out."""
    rng, now, placed = random.Random(seed), {g: list(m) for g, m in groups.items()}, {}
    order = sorted(unplaced)
    rng.shuffle(order)
    for student in order:
        room = [g for g in sorted(now) if limits.get(g) is None or len(now[g]) < (limits[g] or 0)]
        if not room:
            break
        least = min(len(now[g]) for g in room)
        smallest = [g for g in room if len(now[g]) == least]
        rng.shuffle(smallest)
        placed[student] = min(smallest, key=lambda g: _met(student, now[g], past))
        now[placed[student]].append(student)
    return placed


def plan_code(seed: int, plan: list) -> str:
    """The preview's code: the seed, and a check that the same groups come out again."""
    return f"{seed}-{hashlib.sha256(repr(plan).encode()).hexdigest()[:4]}"


def say_sizes(sizes: list[int]) -> str:
    """"3 groups of 5 and 2 groups of 4"."""
    return " and ".join(f"{n} group{'' if n == 1 else 's'} of {size}"
                        for size, n in sorted(Counter(sizes).items(), reverse=True))


# --- Canvas --------------------------------------------------------------------------

def _read(endpoint: str, params: dict | None = None) -> list:
    got = pra._get_all(endpoint, params)
    if not isinstance(got, list):
        raise Stop("Canvas didn't give everything needed (the group sets, groups or students). Nothing was changed.")
    return got


def students_in(course_id: str) -> tuple[list[int], int]:
    """Active students once each (no Test Student, nobody inactive or dropped), and how many more
    are invited but haven't joined."""
    got = [e for e in _read(f"/courses/{course_id}/enrollments", {
        "type[]": "StudentEnrollment", "state[]": ["active", "invited", "creation_pending"]})
        if e.get("user_id") and e.get("type", "StudentEnrollment") == "StudentEnrollment"]
    active = {e["user_id"] for e in got if e.get("enrollment_state") == "active"}
    return sorted(active), len({e["user_id"] for e in got} - active)


def members_of(set_id: int) -> tuple[dict[int, list[int]], dict[int, int | None]]:
    """The set's groups: id -> student ids, and id -> the most it may hold, if it has a limit."""
    groups = _read(f"/group_categories/{set_id}/groups")
    return ({g["id"]: [m["id"] for m in _read(f"/groups/{g['id']}/users")] for g in groups},
            {g["id"]: g.get("max_membership") for g in groups})


def named(sets: list[dict], name: str) -> dict | None:
    same = [s for s in sets if (s.get("name") or "").strip().lower() == name.strip().lower()]
    if len(same) > 1:
        raise Stop(f"This course has {len(same)} group sets named {name!r}. Rename one in Canvas first. "
                   "Nothing was changed.", 2)
    return same[0] if same else None


def _post(endpoint: str, form: dict) -> dict:
    """One create, never sent twice. Raises Stop when it surely or maybe didn't land."""
    try:
        resp = _cr.request("POST", f"{pra.CANVAS_BASE_URL}/api/v1{endpoint}", headers=pra._headers(),
                           data=form, timeout=pra._TIMEOUT, client=requests)
    except (_cr.UnsureWrite, requests.exceptions.RequestException) as e:
        raise Stop("Canvas stopped answering") from e
    if resp.status_code >= 400:
        raise Stop(f"Canvas refused it (HTTP {resp.status_code})")
    try:
        return resp.json()
    except ValueError as e:
        raise Stop("Canvas's answer couldn't be understood") from e


def make_groups(course_id: str, name: str, count: int) -> tuple[int, list[int]]:
    """The new set and its empty groups. Nobody is placed until all of them exist."""
    try:
        set_id = _post(f"/courses/{course_id}/group_categories", {"name": name})["id"]
        return set_id, [_post(f"/group_categories/{set_id}/groups", {"name": f"Group {n}"})["id"]
                        for n in range(1, count + 1)]
    except Stop as e:
        raise Stop(f"{e} while the group set was being made, so no student was put in a group. If {name!r} is in "
                   "People in Canvas, delete it there before trying again.") from e


def place(wanted: dict[int, int]) -> str:
    """Put each student in their group. Returns why it stopped early, or ""."""
    missed = 0
    why = ""
    for student, group in wanted.items():
        try:
            _post(f"/groups/{group}/memberships", {"user_id": str(student)})
            missed = 0
        except Stop as e:
            why, missed = str(e), missed + 1
            if missed >= 3:  # don't wait out the whole class
                return why
    return why


# --- the run -------------------------------------------------------------------------

def _run(args: argparse.Namespace) -> int:
    course_id = (args.course_id or os.environ.get("CANVAS_COURSE_ID", "")).strip()
    if not (pra.CANVAS_API_TOKEN and pra.CANVAS_BASE_URL and course_id):
        raise Stop("The Canvas address, token or course isn't set up in this folder.", 2)
    if args.list:
        print("\n".join(pra.format_group_sets(_read(f"/courses/{course_id}/group_categories"))) or "  (none)")
        return 0
    guard.enforce(base_url=pra.CANVAS_BASE_URL, headers=pra._headers(), course_id=course_id,
                  mode="write" if args.apply else "preview", allow_override=args.allow_enrolled,
                  label="group set target")
    sets = _read(f"/courses/{course_id}/group_categories")
    (students, invited), existing = students_in(course_id), named(sets, args.name)
    earlier: list[list[int]] = []
    for name in args.apart_from:
        found = named(sets, name)
        if not found:
            raise Stop(f"This course has no group set named {name!r}. Nothing was changed.", 2)
        groups = members_of(found["id"])[0]
        if not any(groups.values()):
            raise Stop(f"No student is in a group in {name!r}, so there's nobody to keep apart. Nothing was changed.", 2)
        earlier += groups.values()
    past = past_pairs(earlier)
    seed = int(args.preview_code.split("-")[0]) if args.preview_code else random.randrange(1, 10000)

    print(f"Group set: {args.name}   ({'MAKING THE CHANGE' if args.apply else 'PREVIEW'})")
    print(f"  {len(students)} active students in the course")
    if invited:
        print(f"  {invited} more invited but not in the course yet: they get no group now")
    wanted: dict[int, int] = {}
    if args.add_unplaced:
        if not existing:
            raise Stop(f"This course has no group set named {args.name!r}. Nothing was changed.", 2)
        if existing.get("self_signup"):
            raise Stop(f"Students can still choose their own group in {args.name!r}. Turn self sign-up off for it in "
                       "Canvas first (People, the set's Edit), so nobody who signs up meanwhile is moved. Nothing was "
                       "changed.", 2)
        set_id = existing["id"]
        groups, limits = members_of(set_id)
        if not groups:
            raise Stop(f"{args.name!r} has no groups to add students to. Nothing was changed.", 2)
        if args.size:
            limits = {g: min(args.size, most or args.size) for g, most in limits.items()}
        unplaced = sorted(set(students) - {m for members in groups.values() for m in members})
        wanted = top_up(unplaced, groups, limits, past, seed)
        after = {g: members + [s for s, to in wanted.items() if to == g] for g, members in groups.items()}
        print(f"  {len(unplaced)} without a group; {len(wanted)} to add. Nobody already in a group moves.")
        if len(wanted) < len(unplaced):
            print(f"  {len(unplaced) - len(wanted)} can't be added: every group is full.")
        split_up = list(after.values())
        biggest, grown = max(map(len, groups.values())), max(map(len, split_up))
        if grown > biggest:
            print(f"  The biggest group grows from {biggest} to {grown} students.")
        again = repeats(split_up, past) - repeats(list(groups.values()), past)
    else:
        if existing:
            raise Stop(f"This course already has a group set named {args.name!r}. To add students who have no group "
                       "yet, use --add-unplaced; for new groups, choose another name. Nothing was changed.", 2)
        if len(students) < 2 or (args.groups or 1) > len(students):
            raise Stop("There aren't enough active students for that. Nothing was changed.", 2)
        split_up = split(students, group_sizes(len(students), args.size, args.groups), past, seed)
        again = repeats(split_up, past)
    print(f"  {'afterwards' if args.add_unplaced else 'groups'}: {say_sizes([len(g) for g in split_up])}")
    if args.apart_from:
        print(f"  {again} pair(s) of past groupmates end up together again")
    if args.add_unplaced and not wanted:
        print("\nNothing to add." if not unplaced else "\nNothing was changed.")
        return 1 if unplaced and args.apply else 0
    code = plan_code(seed, sorted(wanted.items()) if args.add_unplaced else split_up)
    if not args.apply:
        print(f"\nNothing was changed. To make exactly this, add --apply --preview-code {code}.")
        return 0
    if code != args.preview_code:
        raise Stop("The class, the groups or what was asked changed since that preview, so these wouldn't be the "
                   "groups it counted. Preview again. Nothing was changed.", 2)

    if not args.add_unplaced:
        set_id, ids = make_groups(course_id, args.name, len(split_up))
        wanted = {s: g for g, members in zip(ids, split_up) for s in members}
    left = len(unplaced) - len(wanted) if args.add_unplaced else 0
    rerun = " ".join(["--add-unplaced", *([f"--size {args.size}"] if args.size else []),
                      *(f'--apart-from "{name}"' for name in args.apart_from)])
    why = place(wanted)
    # What's done comes from reading it back, not from Canvas's answers (#445)
    try:
        back = members_of(set_id)[0]
    except Stop:
        raise Stop("The students were sent to their groups, but Canvas couldn't be read afterwards, so it isn't sure "
                   f"all of them are in one. Look with {rerun}: it adds only those without a group.") from None
    done = sum(1 for s, g in wanted.items() if s in back.get(g, []))
    print(f"\n  {done} of {len(wanted)} students are in their group in Canvas: {say_sizes([len(m) for m in back.values()])}")
    if done < len(wanted):
        print(f"  {len(wanted) - done} aren't{f' ({why})' if why else ''}. Preview again with {rerun}: it adds "
              "only students without a group.")
    return 1 if left or done < len(wanted) else 0


@_cr.stops_plainly
def main(argv: list[str] | None = None) -> int:
    force_utf8_console()  # #123
    ap = argparse.ArgumentParser(description="Make a group set with random groups, or add students without a group to one.")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--name", help="The group set's name: a new one, or an existing one with --add-unplaced")
    what.add_argument("--list", action="store_true", help="Read-only: list this course's group sets")
    ap.add_argument("--size", type=int, help="The most students a group can have")
    how = ap.add_mutually_exclusive_group()
    how.add_argument("--groups", type=int, help="New set: how many groups")
    how.add_argument("--add-unplaced", action="store_true",
                     help="Existing set: add active students without a group to the smallest groups")
    ap.add_argument("--apart-from", action="append", default=[], metavar="SET",
                    help="Keep students who shared a group in this group set apart where possible (repeat for more sets)")
    ap.add_argument("--preview-code", help="The code the preview printed; --apply needs it, so the groups are the "
                                           "ones it counted")
    ap.add_argument("--course-id", help="Canvas course ID (default: CANVAS_COURSE_ID)")
    add_write_flag(ap, "--apply", action="store_true", help="Make the change in Canvas. Without it, only a preview.")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="change a course with students: after a plain yes to the question the toolkit prints, "
                         "for this change only")
    args = ap.parse_args(argv)
    if args.name is not None and not args.name.strip():
        ap.error("--name can't be empty")
    if args.name and not (args.size or args.groups or args.add_unplaced):
        ap.error("with --name, say --size, --groups or --add-unplaced")
    if (args.size is not None and args.size < 2) or (args.groups is not None and args.groups < 1):
        ap.error("--size has to be 2 or more, and --groups 1 or more")
    if args.size and args.groups:
        ap.error("say --size or --groups, not both")
    if args.preview_code and not re.fullmatch(r"\d{1,9}-[0-9a-f]{4}", args.preview_code):
        ap.error("--preview-code isn't one a preview printed, such as 4821-3fa9")
    if args.apply and args.name and not args.preview_code:
        ap.error("--apply needs --preview-code: preview first, and give back the code it prints")
    try:
        return _run(args)
    except Stop as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
