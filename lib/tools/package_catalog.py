#!/usr/bin/env python3
"""Generate the agent-package registry and human-readable catalog from manifests.

Read-only inputs (agent-packages/*/manifest.yaml), deterministic outputs
(agent-packages/registry.yaml, agent-packages/CATALOG.md, and each skill's tool
table in skills/*/SKILL.md between the canvas-toolbox:tools markers, #787). Run after any manifest
change and commit the regenerated files — this is not a runtime dependency, it is
documentation generation, so CI checks the output is current rather than running
this on every request.

A meta/toolkit tool, not a package member (like cb_init, cb_update, cb_report_bug —
see AGENTS.md's meta/lifecycle carve-out): it describes all packages, so it cannot
belong to one.

Usage:
  uv run python lib/tools/package_catalog.py
  uv run python lib/tools/package_catalog.py --check   # exit 1 if output is stale
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
PACKAGE_GLOB = "agent-packages/*/manifest.yaml"
REGISTRY_PATH = REPO_ROOT / "agent-packages" / "registry.yaml"
CATALOG_PATH = REPO_ROOT / "agent-packages" / "CATALOG.md"

EFFECT_LABELS = {
    "read": "read",
    "local_write": "local write",
    "canvas_content_write": "Canvas content write",
    "canvas_grade_comment_write": "Canvas grade/comment write",
    "canvas_student_intervention": "Canvas per-student intervention",
    "external_write": "change outside Canvas",
}


def load_packages(repo_root: Path) -> list[dict]:
    packages = []
    for path in sorted(repo_root.glob(PACKAGE_GLOB)):
        packages.append(yaml.safe_load(path.read_text(encoding="utf-8")))
    return packages


# #787: each skill lists its tools, between these markers, generated from the manifests.
TOOLS_START = ("<!-- canvas-toolbox:tools (generated from agent-packages/*/manifest.yaml by "
               "package_catalog.py: edit the manifests, not this table) -->")
TOOLS_END = "<!-- /canvas-toolbox:tools -->"


def _asks_every_time(tool: dict) -> bool:
    """Approval in the manifest, or one of the tools the course is never offered to
    remember (printing, writing into other course folders): those ask every run too."""
    from allow_learning import _ALWAYS_ASK
    return tool["approval"] != "none" or tool["command"].rsplit("/", 1)[-1] in _ALWAYS_ASK


def _route(tool: dict) -> str:
    """How the tool changes Canvas, for the skill table (#814)."""
    route = tool.get("canvas_route")
    if route == "folder":
        return "from the course folder"
    if route == "other_course":
        return "in another course, from the course folder"
    if route == "direct":
        return f"directly: {tool.get('canvas_route_why', '')}".strip()
    return "doesn't"


def _skill_section(tools: list[dict]) -> str:
    rows = "\n".join(
        f"| `{t['command'].rsplit('/', 1)[-1]}` | {t['summary'].replace('|', '/')} | "
        f"{_route(t).replace('|', '/')} | {'yes' if _asks_every_time(t) else 'no'} |"
        for t in sorted(tools, key=lambda t: t["command"]))
    return (f"{TOOLS_START}\n## Tools for this kind of work\n\n"
            "What each tool does for the course, how it changes Canvas (from the course "
            "folder, directly, or in another course), and whether it asks the instructor "
            "first every time (a tool that changes Canvas asks before each change).\n\n"
            "| Tool | What it does | How it changes Canvas | Asks first, every time |\n"
            "|---|---|---|---|\n"
            f"{rows}\n{TOOLS_END}\n")


def skill_tables(repo_root: Path, packages: list[dict]) -> dict[Path, str]:
    """Each skill's SKILL.md with its generated tool table, replaced where it already
    is, or added at the end. The hand-written prose is never touched. A skill with no
    tools gets no table."""
    out: dict[Path, str] = {}
    for pkg in packages:
        for skill in pkg["skills"]:
            tools = [t for t in pkg["tools"] if t.get("skill") == skill["id"]]
            path = repo_root / skill["path"] / "SKILL.md"
            text = path.read_text(encoding="utf-8")
            starts, ends = text.count(TOOLS_START), text.count(TOOLS_END)
            if (starts, ends) not in ((0, 0), (1, 1)) or (
                    starts and text.index(TOOLS_END) < text.index(TOOLS_START)):
                raise ValueError(f"{skill['path']}/SKILL.md: the generated tool table's markers "
                                 "are missing one half, doubled or out of order; fix them by hand "
                                 "so no guidance is lost")
            section = _skill_section(tools) if tools else ""
            if starts:
                head, rest = text.split(TOOLS_START, 1)
                tail = rest.split(TOOLS_END, 1)[1].lstrip("\n")
                text = head + section + (("\n" + tail) if tail and section else tail)
            elif section:
                text = text.rstrip("\n") + "\n\n" + section
            out[path] = text
    return out


def build_registry(packages: list[dict]) -> dict:
    return {
        "schema_version": 1,
        "generated_by": "lib/tools/package_catalog.py",
        "packages": [
            {
                "id": pkg["id"],
                "version": pkg["version"],
                "name": pkg["name"],
                "ships": pkg["ships"],
                "skills": [s["id"] for s in pkg["skills"]],
                "tool_count": len(pkg["tools"]),
            }
            for pkg in packages
        ],
    }


def render_catalog(packages: list[dict]) -> str:
    lines = [
        "# Canvas Toolbox Agent Package Catalog",
        "",
        "Generated by `lib/tools/package_catalog.py` from `agent-packages/*/manifest.yaml`. "
        "Do not hand-edit — regenerate after any manifest change.",
        "",
    ]
    for pkg in packages:
        lines.append(f"## {pkg['name']} (`{pkg['id']}`)")
        lines.append("")
        lines.append(pkg["description"])
        lines.append("")
        lines.append(f"- **Version:** {pkg['version']}")
        lines.append(f"- **Skills:** {', '.join(s['id'] for s in pkg['skills'])}")
        lines.append(f"- **Entry prompt:** `{pkg['entry_prompt']}`")
        lines.append(f"- **Data classes:** {', '.join(pkg['data_access']['classes'])}")
        lines.append(f"- **Credentials:** {', '.join(pkg['credentials']) or 'none'}")
        counts = Counter(t["effect"] for t in pkg["tools"])
        breakdown = ", ".join(
            f"{counts[e]} {EFFECT_LABELS[e]}" for e in EFFECT_LABELS if counts.get(e)
        )
        lines.append(f"- **Tools ({len(pkg['tools'])}):** {breakdown}")
        lines.append("")
        described = [t for t in pkg["tools"] if t.get("summary")]
        if described:  # #781: one plain sentence per tool, grouped under its skill
            for tool in sorted(described, key=lambda t: (t.get("skill", ""), t["command"])):
                name = tool["command"].rsplit("/", 1)[-1]
                lines.append(f"- `{name}` ({tool.get('skill', '?')}): {tool['summary']}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument(
        "--check", action="store_true", help="exit 1 if generated output is stale"
    )
    args = parser.parse_args(argv)

    packages = load_packages(args.repo_root)
    registry = build_registry(packages)
    registry_text = yaml.safe_dump(registry, sort_keys=False, default_flow_style=False, width=100)
    catalog_text = render_catalog(packages)

    skills = skill_tables(args.repo_root, packages)
    registry_path = args.repo_root / "agent-packages" / "registry.yaml"
    catalog_path = args.repo_root / "agent-packages" / "CATALOG.md"

    if args.check:
        current_registry = registry_path.read_text(encoding="utf-8") if registry_path.is_file() else ""
        current_catalog = catalog_path.read_text(encoding="utf-8") if catalog_path.is_file() else ""
        stale_skills = [p for p, t in skills.items() if p.read_text(encoding="utf-8") != t]
        if current_registry != registry_text or current_catalog != catalog_text or stale_skills:
            print("package catalog: STALE — run `uv run python lib/tools/package_catalog.py`")
            return 1
        print("package catalog: up to date")
        return 0

    registry_path.write_text(registry_text, encoding="utf-8")
    catalog_path.write_text(catalog_text, encoding="utf-8")
    for path, text in skills.items():
        if path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
    print(f"wrote {registry_path}, {catalog_path} and the skills' tool tables")
    return 0


if __name__ == "__main__":
    sys.exit(main())
