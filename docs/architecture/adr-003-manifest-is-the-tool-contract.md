# ADR-003: The package manifest entry is the tool contract

**Status:** accepted  
**Date:** 2026-12-09  
**Spec:** #781 · **First ticket:** #785

## Context

The toolkit has about 136 tools and 10 skills organized by kind of work. Three readers need to know what a tool is: the v2 skills (an agent in a course folder picks a tool by reading its skill), the v3 desktop app (it copies the package manifests into its own capability file and refuses any tool or write they don't allow), and any future MCP server. Before this ADR, a tool's plain description lived only in prose. Some was in a skill and some was in the tool's own docstring, and 51 declared tools were named in no skill at all. Each reader would have had to write its own description, and the words would drift.

We considered turning tools into skills, one skill each, or into separate plugins. Both put the work of keeping things apart on each instructor and each chat. They also go against "a skill is a kind of work": an agent choosing among 100+ skills does worse than choosing a skill, then a tool in it.

## Decision

Each tool entry in `agent-packages/*/manifest.yaml` is the one contract for that tool. Alongside `command`, `effect`, `data_class` and `approval`, it carries:

- **`summary`**: one plain sentence about what the tool does for the course, in glossary words, with no tool or flag names (`package_validate` checks the wording).
- **`skill`**: the one skill in the same package that owns the tool.
- **`canvas_route`** (since #814, on a tool that changes Canvas and only there): `folder` for the update from the course folder, `other_course` for the course folder sent to another course, `direct` for any other change. A `direct` tool also has **`canvas_route_why`**, one plain sentence on why the update can't make the change. The schema and `package_validate` both require them.

Skills stay hand-written prose by kind of work. Their tool lists are generated from the manifests (#787). The desktop app and any MCP server read the same fields. Tools stay in one bundle and are never split into separate plugins.

## Consequences

- One place to change a tool's description, checked by CI, and read the same way by the chat, the app and the catalog.
- The fields are optional until every package has them (#785, #786); then they become required (#787).
- The manifests now carry course-facing wording, so a summary that drifts from the glossary is a review finding, like any other tool message.
- The desktop app hears about the fields through a handoff (#788; `canvas_route` added to the same note for #814). This repo never edits the app's repo.
