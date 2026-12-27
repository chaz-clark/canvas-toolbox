#!/usr/bin/env python3
"""The builder skills: for changing the toolkit, never for a course folder (#1058).

They're kept in builder-skills/, where no AI tool looks, because a nested course folder
holds a clone of this repo and Claude Code loads the skills of any subfolder it reads
from. `--link` puts links to them in .claude/skills/ and .agents/skills/ of this clone;
the links are gitignored, so a clone doesn't come with them, and setting up or updating a
course folder takes any out of its copy of the toolkit.

Each is an unchanged copy, with its licence, from the version in
builder-skills/upstream.json. Don't edit one: `--check` (and the tests) fail. Send the
change upstream, or `--refresh` to a newer version.

Usage:
  uv run python scripts/builder_skills.py --link      # once in each clone or worktree
  uv run python scripts/builder_skills.py --check     # exit 1 if a copy was edited
  uv run python scripts/builder_skills.py --refresh mattpocock/skills --ref v1.3.2
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
FOLDER = "builder-skills"
RECORD = f"{FOLDER}/upstream.json"
RUNTIMES = (".claude/skills", ".agents/skills")


def record(root: Path = ROOT) -> dict:
    return json.loads((root / RECORD).read_text(encoding="utf-8"))


def names(root: Path = ROOT) -> list[str]:
    return sorted(s for source in record(root)["sources"] for s in source["skills"])


def folder_hash(folder: Path) -> str:
    """Of every file's path and content, as Make-AI-Agents records it."""
    h = hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        rel = p.relative_to(folder)
        if p.is_file() and not {"__pycache__", ".DS_Store"} & set(rel.parts):
            h.update(rel.as_posix().encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def problems(root: Path = ROOT) -> list[str]:
    out = []
    for source in record(root)["sources"]:
        for name, sha in source["skills"].items():
            folder = root / FOLDER / name
            if not (folder / "SKILL.md").is_file():
                out.append(f"{FOLDER}/{name} is missing")
                continue
            licence = folder / "LICENSE"
            if not licence.is_file() or "Permission is hereby granted" not in licence.read_text(encoding="utf-8"):
                out.append(f"{FOLDER}/{name} has lost its licence")
            if folder_hash(folder) != sha:
                out.append(f"{FOLDER}/{name} isn't the copy from {source['repo']} {source['version']}: "
                           "put it back, and send the change there")
    extra = {p.name for p in (root / FOLDER).iterdir() if p.is_dir()} - set(names(root))
    return out + [f"{FOLDER}/{n} isn't in {RECORD}" for n in sorted(extra)]


def in_course_folder(root: Path) -> bool:
    sys.path.insert(0, str(ROOT / "lib" / "tools"))
    from cb_init import COURSE_MARKERS
    return root.name == ".canvas-toolbox" or any((root.parent / m).exists() for m in COURSE_MARKERS)


def link(root: Path = ROOT) -> int:
    if in_course_folder(root):
        print("This copy of the toolkit is inside a course folder. The builder skills are for "
              "changing the toolkit itself, so they aren't linked here.")
        return 2
    links = {root / runtime / name: os.path.relpath(root / FOLDER / name, root / runtime)
             for runtime in RUNTIMES for name in names(root)}
    new = {at: to for at, to in links.items() if not (at.is_symlink() and os.readlink(at) == to)}
    taken = [at for at in new if at.exists() or at.is_symlink()]
    if taken:
        print("Nothing linked. Already there, and not one of these links: "
              + ", ".join(at.relative_to(root).as_posix() for at in taken))
        return 1
    for at, to in new.items():
        at.parent.mkdir(parents=True, exist_ok=True)
        at.symlink_to(to, target_is_directory=True)
    print(f"{len(names(root))} builder skills linked for Claude Code and Codex.")
    return 0


def _get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "skills-refresh"}),
                                timeout=60) as r:
        return r.read()


def unpack(archive: bytes) -> dict[str, bytes]:
    """{path in the repo: content}, without the archive's top folder."""
    out = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for m in tar:
            parts = PurePosixPath(m.name).parts[1:]
            f = tar.extractfile(m) if m.isfile() else None
            if f and parts and ".." not in parts:
                out["/".join(parts)] = f.read()
    return out


def refresh(root: Path, repo: str, version: str, commit: str, files: dict[str, bytes]) -> None:
    """Replace one source's skills with this version's. Nothing is written unless every
    skill and the licence are there."""
    data = record(root)
    source = next((s for s in data["sources"] if s["repo"] == repo), None)
    if source is None:
        sys.exit(f"{repo} isn't a source in {RECORD}")
    licence = files.get("LICENSE", b"")
    if b"Permission is hereby granted" not in licence:
        sys.exit(f"{repo} {version} has no MIT licence: nothing written")
    new = {}
    for name in source["skills"]:
        at = [p.removesuffix("SKILL.md") for p in files
              if p.startswith("skills/") and p.endswith(f"/{name}/SKILL.md")]
        if len(at) != 1:
            sys.exit(f"{repo} {version} doesn't have one skill named {name}: nothing written")
        new[name] = {p.removeprefix(at[0]): b for p, b in files.items() if p.startswith(at[0])
                     and not p.removeprefix(at[0]).startswith("evals/")}  # tests of the skill, run there
    for name, content in new.items():
        folder = root / FOLDER / name
        shutil.rmtree(folder, ignore_errors=True)
        for rel, body in {**content, "LICENSE": licence}.items():
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            (folder / rel).write_bytes(body)
        source["skills"][name] = folder_hash(folder)
    source.update(version=version, commit=commit)
    (root / RECORD).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--link", action="store_true", help="link them into this clone")
    what.add_argument("--check", action="store_true", help="exit 1 if a copy was edited")
    what.add_argument("--refresh", metavar="REPO", help="replace the skills from this source")
    ap.add_argument("--ref", help="with --refresh: the tag or commit to take")
    args = ap.parse_args()
    if args.link:
        return link()
    if args.refresh:
        if not args.ref:
            ap.error("--refresh needs --ref")
        commit = json.loads(_get(f"https://api.github.com/repos/{args.refresh}/commits/{args.ref}"))["sha"]
        refresh(ROOT, args.refresh, args.ref, commit,
                unpack(_get(f"https://codeload.github.com/{args.refresh}/tar.gz/{commit}")))
        print("Read the diff before committing: these are instructions agents will follow.")
        return 0
    found = problems()
    print("\n".join(found) or f"{len(names())} builder skills are unchanged copies.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
