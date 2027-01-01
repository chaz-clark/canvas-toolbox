#!/usr/bin/env python3
"""
group_set_random.py — make a group set and split the class into random groups, or add
students who have no group yet to an existing set (#1173).

WHAT IT DOES
  - New set (`--name` with `--size` or `--groups`): makes the group set and its groups, and puts
    every active student in one at random. `--size` is the most a group can have; group sizes
    stay within one of each other (23 students, `--size 5`: three groups of 5, two of 4).
  - `--apart-from "<group set>"` (repeat for more): keeps students who were in a group together
    in those sets apart as far as it can, and says how many pairs had to repeat.
  - Late students (`--name "<existing set>" --add-unplaced`): puts active students without a
    group in the smallest groups.

WHAT IT NEVER DOES
  Move or remove a student who is already in a group, or change a set that exists other than
  by adding students without a group. To shuffle again, make a new set.

FERPA
  Counts only. Canvas's answers hold student names; this keeps only numeric ids in memory and
  prints neither.

PREVIEW FIRST
  Without `--apply` nothing is changed. The preview prints a seed: give it back with `--seed`
  when you apply, so the groups are the ones the preview counted.

Usage:
  uv run python lib/tools/group_set_random.py --list
  uv run python lib/tools/group_set_random.py --name "Review 2 groups" --size 5
  uv run python lib/tools/group_set_random.py --name "Review 2 groups" --size 5 \\
      --apart-from "Review 1 groups" --seed 4821 --apply
  uv run python lib/tools/group_set_random.py --name "Review 2 groups" --add-unplaced

Exit codes: 0 preview, nothing to do, or every student placed and read back · 1 some weren't,
or Canvas couldn't be read · 2 a wrong option or setting
"""
from __future__ import annotations

import argparse
import os
import random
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


def split(students: list[int], sizes: list[int], past: Past, seed: int, tries: int = 12) -> list[list[int]]:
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
        better = bool(past)
        while better:
            better = False
            for a, b in combinations(range(len(groups)), 2):
                for i in range(len(groups[a])):
                    for j in range(len(groups[b])):
                        x, y = groups[a][i], groups[b][j]
                        rest_a, rest_b = groups[a][:i] + groups[a][i + 1:], groups[b][:j] + groups[b][j + 1:]
                        if (_met(y, rest_a, past) + _met(x, rest_b, past)
                                < _met(x, rest_a, past) + _met(y, rest_b, past)):
                            groups[a][i], groups[b][j], better = y, x, True
        found = repeats(groups, past)
        if fewest is None or found < fewest:
            best, fewest = groups, found
        if not found:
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


def students_in(course_id: str) -> list[int]:
    """Active students once each: no Test Student, nobody inactive or dropped."""
    got = _read(f"/courses/{course_id}/enrollments", {"type[]": "StudentEnrollment", "state[]": "active"})
    return sorted({e["user_id"] for e in got if e.get("user_id") and e.get("type", "StudentEnrollment") == "StudentEnrollment"})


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
    return resp.json()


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
    students, existing = students_in(course_id), named(sets, args.name)
    earlier: list[list[int]] = []
    for name in args.apart_from:
        found = named(sets, name)
        if not found:
            raise Stop(f"This course has no group set named {name!r}. Nothing was changed.", 2)
        earlier += members_of(found["id"])[0].values()
    past, seed = past_pairs(earlier), args.seed if args.seed is not None else random.randrange(1, 10000)

    print(f"Group set: {args.name}   ({'MAKING THE CHANGE' if args.apply else 'PREVIEW'})")
    print(f"  {len(students)} active students in the course")
    wanted: dict[int, int] = {}
    if args.add_unplaced:
        if not existing:
            raise Stop(f"This course has no group set named {args.name!r}. Nothing was changed.", 2)
        set_id = existing["id"]
        groups, limits = members_of(set_id)
        if not groups:
            raise Stop(f"{args.name!r} has no groups to add students to. Nothing was changed.", 2)
        unplaced = sorted(set(students) - {m for members in groups.values() for m in members})
        wanted = top_up(unplaced, groups, limits, past, seed)
        after = {g: members + [s for s, to in wanted.items() if to == g] for g, members in groups.items()}
        print(f"  {len(unplaced)} without a group; {len(wanted)} to add. Nobody already in a group moves.")
        if len(wanted) < len(unplaced):
            print(f"  {len(unplaced) - len(wanted)} can't be added: every group is full.")
        split_up = list(after.values())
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
        print("\nNothing to add.")
        return 0
    if not args.apply:
        print(f"\nNothing was changed. To make exactly this, add --apply --seed {seed}.")
        return 0

    if not args.add_unplaced:
        set_id, ids = make_groups(course_id, args.name, len(split_up))
        wanted = {s: g for g, members in zip(ids, split_up) for s in members}
    why = place(wanted)
    # What's done comes from reading it back, not from Canvas's answers (#445)
    try:
        back = members_of(set_id)[0]
    except Stop:
        raise Stop("The students were sent to their groups, but Canvas couldn't be read afterwards, so it isn't sure "
                   "all of them are in one. Look with --add-unplaced: it adds only those without a group.") from None
    done = sum(1 for s, g in wanted.items() if s in back.get(g, []))
    print(f"\n  {done} of {len(wanted)} students are in their group in Canvas: {say_sizes([len(m) for m in back.values()])}")
    if done < len(wanted):
        print(f"  {len(wanted) - done} aren't{f' ({why})' if why else ''}. Run it again with --add-unplaced: it adds only "
              "students without a group.")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()  # #123
    ap = argparse.ArgumentParser(description="Make a group set with random groups, or add students without a group to one.")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--name", help="The group set's name: a new one, or an existing one with --add-unplaced")
    what.add_argument("--list", action="store_true", help="Read-only: list this course's group sets")
    how = ap.add_mutually_exclusive_group()
    how.add_argument("--size", type=int, help="New set: the most students a group can have")
    how.add_argument("--groups", type=int, help="New set: how many groups")
    how.add_argument("--add-unplaced", action="store_true",
                     help="Existing set: add active students without a group to the smallest groups")
    ap.add_argument("--apart-from", action="append", default=[], metavar="SET",
                    help="Keep students who shared a group in this group set apart where possible (repeat for more sets)")
    ap.add_argument("--seed", type=int, help="The preview's number, so the groups are the ones it counted")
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
        ap.error("a group needs at least 2 students, and a set at least 1 group")
    try:
        return _run(args)
    except Stop as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
