"""The course folder's content folders, by their old names or their new ones (#824, #826).

  canvas: Canvas's copy of the course (HTML), replaced by a refresh; don't edit
  text:   the same pages as Markdown, where the instructor edits
  instructor: the instructor's own files, never sent by a course update
  blueprint: the Blueprint's copy, written by the Blueprint update

A course folder uses one set of names. One new folder is enough to mean the new set;
if any old folder exists too, a tool stops before changing anything, because a mix is
how an edit ends up in the folder the update doesn't send. A folder with neither
(a fresh clone, whose folders are all gitignored) goes by its .gitignore: the new
names if it lists them and none of the old, otherwise the old. A brand-new course
folder gets the new names because setup makes them and lists them (#827).

Every tool asks this module instead of naming the folders itself.
"""
from __future__ import annotations

from pathlib import Path

OLD = {"canvas": "course", "text": "course_src", "instructor": "course_ref",
       "blueprint": "blueprint_course"}
NEW = {"canvas": "canvas-copy", "text": "course-text", "instructor": "instructor-files",
       "blueprint": "blueprint-copy"}


class MixedFolderNames(SystemExit):
    """The course folder has folders by both the old and the new names."""


def _found(root: Path, names: dict[str, str]) -> list[str]:
    return [n for n in names.values() if (root / n).is_dir()]


def names(root: Path | str = ".") -> dict[str, str]:
    """The names this course folder uses. Stops if it has both sets."""
    root = Path(root)
    old, new = _found(root, OLD), _found(root, NEW)
    if old and new:
        raise MixedFolderNames(
            "Nothing was changed: this course folder has folders by both the old and the "
            "new names, and a course folder uses one set or the other. Ask the instructor "
            "which set holds the current course before anything is moved or removed. "
            "Old: " + ", ".join(f"{n}/" for n in old) + ". New: "
            + ", ".join(f"{n}/" for n in new) + ".")
    if new:
        return dict(NEW)
    if old:
        return dict(OLD)
    return dict(NEW if _ignore_file_says_new(root) else OLD)


def _ignore_file_says_new(root: Path) -> bool:
    """A course folder with neither set yet: a fresh clone, whose folders are all
    gitignored, or a subfolder like master/ (#830). Its .gitignore says which names it
    uses: the new ones if it lists them and none of the old (#827 review). Looks in the
    folder and up to the top of its git repository."""
    for d in (root.resolve(), *root.resolve().parents):
        ignore = d / ".gitignore"
        if ignore.is_file():
            listed = {line.strip().strip("/") for line in
                      ignore.read_text(encoding="utf-8", errors="replace").splitlines()}
            if listed & set(NEW.values()) or listed & set(OLD.values()):
                return bool(listed & set(NEW.values())) and not listed & set(OLD.values())
        if (d / ".git").exists():
            break
    return False


def names_quiet(root: Path | str = ".") -> dict[str, str]:
    """Like names(), but never stops: for a tool's constants at import time, so its
    help still shows. The tool calls check() before it reads or changes anything."""
    try:
        return names(root)
    except MixedFolderNames:
        return dict(OLD)


def folder(kind: str, root: Path | str = ".") -> Path:
    """The folder for `kind` (canvas, text, instructor, blueprint), relative to the
    course folder, as the tools have always used it."""
    return Path(names_quiet(root)[kind])


def course_root(start: Path | None = None) -> Path | None:
    """The course folder holding `start` (default: here), found by walking up as the
    .env is: the nearest folder with a copy of the course from Canvas. None outside
    one (#912, #920)."""
    here = (start or Path.cwd()).resolve()
    for root in (here, *here.parents):
        if (root / ".canvas" / "index.json").is_file() and \
                (root / folder("canvas", root)).is_dir():
            return root
    return None


def check(root: Path | str = ".") -> None:
    """Stop if the course folder mixes the old and the new names."""
    names(root)


# What each new folder says about itself (#827). course-text/ gets none: a Markdown
# file there with no page in Canvas is reported as one (#672).
READMES = {
    "canvas": (
        "# Canvas copy\n\n"
        "This is Canvas's copy of your course: a refresh from Canvas writes it, and an "
        "update sends it. Don't edit the pages here: edit them in `course-text/`, which "
        "is built into this folder before an update. (Classic Quiz question files, "
        "`*.questions.json`, are the exception: they're edited here.)\n"),
    "instructor": (
        "# Instructor files\n\n"
        "Your own files for this course: answer keys, drafts of assignments before they "
        "go into Canvas, teaching notes, templates and helper scripts. A course update "
        "never sends anything from this folder to Canvas, and a refresh never changes "
        "it. A file reaches Canvas only if you choose to upload it to Canvas Files.\n"),
}


def make_new_folders(root: Path | str) -> list[Path]:
    """Make the new course-content folders (not the Blueprint copy, which the Blueprint
    update makes), each README written once. Returns the folders made."""
    root = Path(root)
    made = []
    for kind in ("canvas", "text", "instructor"):
        path = root / NEW[kind]
        if not path.is_dir():
            path.mkdir(parents=True)
            made.append(path)
        readme = path / "README.md"
        if kind in READMES and not readme.exists():
            readme.write_text(READMES[kind], encoding="utf-8")
    return made
