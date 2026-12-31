#!/usr/bin/env python3
"""Try a toolkit tool on a practice Canvas: fake work, real tools, lost replies on demand.

For maintainers. It talks only to a Canvas on this computer (http://localhost), in a course
whose students are made up, and deletes the fake work it made. Tests use a fake Canvas and
are quicker; this shows what a real one does.

From the command line, one run of one tool on a new fake assignment:

    uv run python scripts/practice_canvas.py --grades 2=2.5,3= -- \\
        grader_correct.py --csv '2=4,3=3' --assignment-id {a} --update --yes --allow-change

  --grades USER=GRADE,...   what Canvas holds first (blank: submitted, not graded)
  --lose N                  Canvas makes the change, but its next N answers never arrive
  --twice                   run it again, to see that nothing is sent twice
  {a}                       stands for the fake assignment's id; a '2=4,3=3' value after
                            --csv becomes a file with user_id and grade

From a script, for a longer story:

    from practice_canvas import Practice
    with Practice() as p:
        a = p.assignment("Fake essay", {2: 2.5, 3: None})
        p.tool("grader_correct.py", "--csv", p.csv("user_id,grade", "3,4"),
               "--assignment-id", a, "--update", "--yes", lose=1)
        print(p.grades(a))

The token is read from CB_PRACTICE_TOKEN_FILE (default: canvas-local/.toolbox_token beside
the toolkit's folder) and is never printed. The course is CB_PRACTICE_COURSE (default 74).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "http://localhost"  # never a setting: this makes and deletes things
ROOT = Path(__file__).resolve().parents[1]
# Runs a tool with the first N changes made in Canvas but their answers lost.
_LOSE = """
import requests, runpy, sys
left = [int(sys.argv[1])]; tool = sys.argv[2]; sys.argv = sys.argv[2:]
def losing(real):
    def send(*a, **k):
        answer = real(*a, **k)
        if left[0] > 0:
            left[0] -= 1
            raise requests.exceptions.ReadTimeout("the answer was lost (practice)")
        return answer
    return send
for verb in ("put", "post", "delete", "patch"):
    setattr(requests, verb, losing(getattr(requests, verb)))
sys.path.insert(0, tool.rsplit("/", 1)[0])
runpy.run_path(tool, run_name="__main__")
"""


def _token() -> str:
    given = os.environ.get("CB_PRACTICE_TOKEN_FILE")
    common = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute",
                             "--git-common-dir"], capture_output=True, text=True).stdout.strip()
    path = Path(given) if given else Path(common).parent.parent / "canvas-local" / ".toolbox_token"
    if not path.is_file():
        sys.exit("No practice Canvas token found. Set CB_PRACTICE_TOKEN_FILE to its file.")
    return path.read_text(encoding="utf-8").strip()


class Practice:
    """A practice course to try tools in. Everything made through it is deleted at the end."""

    def __init__(self, course: str | int | None = None):
        self.course = str(course or os.environ.get("CB_PRACTICE_COURSE") or 74)
        self._tok = _token()
        self._made: list[str] = []
        self._dir = tempfile.TemporaryDirectory(prefix="practice-canvas-")
        self.folder = Path(self._dir.name)

    def __enter__(self) -> Practice:
        return self

    def __exit__(self, *_exc) -> None:
        for path in reversed(self._made):
            try:
                self.canvas("DELETE", path)
            except OSError as e:
                print(f"Not deleted from the practice course: {path} ({e})", file=sys.stderr)
        self._dir.cleanup()

    def canvas(self, method: str, path: str, form: dict | None = None):
        """One request to the practice Canvas, below /api/v1 (or /courses/<id> with `./`)."""
        path = path.replace("./", f"/courses/{self.course}/", 1) if path.startswith("./") else path
        req = urllib.request.Request(
            f"{BASE}/api/v1{path}", method=method, headers={"Authorization": f"Bearer {self._tok}"},
            data=urllib.parse.urlencode(form, doseq=True).encode() if form else None)
        with urllib.request.urlopen(req, timeout=30) as answer:
            text = answer.read()
        return json.loads(text) if text else None

    def made(self, path: str) -> None:
        """Delete this at the end too."""
        self._made.append(path)

    def assignment(self, name: str = "Fake work", grades: dict | None = None, points: float = 4,
                   **fields) -> str:
        """A published assignment. grades: {user_id: grade}, None for submitted and not graded."""
        form = {"assignment[name]": name, "assignment[points_possible]": points,
                "assignment[published]": "true",
                "assignment[submission_types][]": "online_text_entry"}
        form.update({f"assignment[{k}]": v for k, v in fields.items()})
        aid = str(self.canvas("POST", "./assignments", form)["id"])
        self.made(f"./assignments/{aid}")
        for user, grade in (grades or {}).items():
            if grade is None:
                self.submit(aid, user)
            else:
                self.canvas("PUT", f"./assignments/{aid}/submissions/{user}",
                            {"submission[posted_grade]": grade})
        return aid

    def submit(self, aid: str, user: int, text: str = "Fake work") -> None:
        self.canvas("POST", f"./assignments/{aid}/submissions", {
            "submission[submission_type]": "online_text_entry", "submission[body]": text,
            "submission[user_id]": user})

    def csv(self, *lines: str) -> str:
        path = self.folder / f"rows{len(list(self.folder.glob('*.csv')))}.csv"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(path)

    def tool(self, name: str, *args, lose: int = 0, show: bool = True) -> tuple[int, str]:
        """Run a toolkit tool here. lose: that many changes land, but their answers are lost.
        Returns (exit code, what it printed), without the token."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("CANVAS_")}
        env.update(CANVAS_BASE_URL=BASE, CANVAS_API_TOKEN=self._tok, CANVAS_COURSE_ID=self.course,
                   CB_TOKEN_FILE_OFF="1", CB_UPDATE_PINGS_OFF="1", CB_UPDATE_CHECK_OFF="1",
                   CB_NO_POPUP="1", PYTHONIOENCODING="utf-8")
        run = subprocess.run([sys.executable, "-c", _LOSE, str(lose),
                              str(ROOT / "lib" / "tools" / name), *map(str, args)],
                             cwd=self.folder, env=env, capture_output=True, text=True,
                             encoding="utf-8", stdin=subprocess.DEVNULL, timeout=300)
        said = (run.stdout + run.stderr).replace(self._tok, "<token>")
        if show:
            lost = f" ({lose} answer{'' if lose == 1 else 's'} lost)" if lose else ""
            print(f"\n--- {name}{lost}: exit {run.returncode}\n{said.rstrip()}")
        return run.returncode, said

    def grades(self, aid: str) -> dict:
        """What Canvas holds: {user_id: (grade, [comments])} for everyone with either."""
        rows = self.canvas("GET", f"./assignments/{aid}/submissions"
                                  "?include[]=submission_comments&per_page=100")
        return {r["user_id"]: (r["grade"], [c["comment"] for c in r["submission_comments"]])
                for r in rows if r["grade"] is not None or r["submission_comments"]}


def _pairs(text: str) -> list[tuple[str, str]]:
    return [(user.strip(), value.strip()) for user, _, value in
            (part.partition("=") for part in text.split(",") if part.strip())]


def main() -> int:
    argv = sys.argv[1:]
    ours, tool = (argv[:argv.index("--")], argv[argv.index("--") + 1:]) if "--" in argv else (argv, [])
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    ap.add_argument("--grades", default="2=,3=", metavar="USER=GRADE,...")
    ap.add_argument("--points", type=float, default=4)
    ap.add_argument("--lose", type=int, default=0, metavar="N")
    ap.add_argument("--twice", action="store_true")
    args = ap.parse_args(ours)
    if not tool:
        ap.error("put the tool and its options after --")
    with Practice() as p:
        aid = p.assignment(grades={int(u): v or None for u, v in _pairs(args.grades)},
                           points=args.points)
        run = [word.replace("{a}", aid) for word in tool]
        for i, word in enumerate(run[:-1]):
            if word == "--csv" and "=" in run[i + 1]:
                run[i + 1] = p.csv("user_id,grade", *(f"{u},{v}" for u, v in _pairs(run[i + 1])))
        print("In Canvas first:", p.grades(aid))
        code, _ = p.tool(*run, lose=args.lose)
        print("\nIn Canvas now:", p.grades(aid))
        if args.twice:
            code, _ = p.tool(*run)
            print("\nIn Canvas now:", p.grades(aid))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
