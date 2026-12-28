---
name: printing
description: Use when the instructor says "print" and means paper — student work from the grading folder, for manual review alone or alongside the AI grader. Printing it isn't reading or displaying it, so the privacy rules allow it — "print these submissions", "print the ones that need a manual look", "send them to the printer". Word files do not print directly, so this converts them to PDF first, then prints to a named printer. The tool prints; you never read the files.
---

# Printing student work for manual review

**Goal:** the instructor gets the work they asked for on paper, and nothing prints until they've
said yes to the count and the printer.

The instructor names a **printer**; `grader_print.py` does the rest. This is a
convenience for paper review, not a grading step: nothing it does reaches a student or
Canvas.

> **FERPA:** you never open, read, or `cat` the files being printed (they are local only).
> The script reads and prints them in-process and reports only counts and file *types*,
> never names or contents. The instructor reads the paper. Keep it that way: do not
> list file names back to the chat.

## Steps

1. **Which work?** "Everything in my grading folder" is fine to preview: lists of names and other
   file types are skipped. A folder (searched recursively) or specific files the instructor
   names, typically the submissions marked for manual review. If they say "the ones
   that need review", ask which students or which folder; do not guess.
2. **Which printer?** Run `uv run python lib/tools/grader_print.py --list-printers` and
   let the instructor pick. Printer names are exact; a wrong one is rejected.
3. **Preview first:**
   `uv run python lib/tools/grader_print.py <paths> --printer "<name>"` reports how many
   PDFs, how many Word/Office files (to be converted), and any unsupported types.
4. **Tell the instructor the count and the printer, wait for a plain yes, then** run it
   again with `--apply`. Printing is physical and can't be undone. The toolkit never
   offers to remember this tool, so Claude Code asks each time (unless a broader rule
   the instructor added already allows it); your chat question is the safeguard.
5. Report the tool's final line (sent / failed). If conversions failed, relay the reason.

## Word and Office files

`.docx`, `.doc`, `.odt`, `.rtf`, `.pptx` do not print directly. The tool converts each to
PDF in a temp folder (deleted afterward) and prints the PDF. Converter order:
LibreOffice -> Word via PowerShell (Windows) -> `textutil` + Chrome (Mac; plainer
layout). If none is available it says so: install **LibreOffice** (free, works on Mac
and Windows) and re-run.

## Printing on each OS

- **Mac / Linux:** uses `lp -d <printer>`.
- **Windows:** uses SumatraPDF if installed (silent, reliable); otherwise the PDF app's
  "PrintTo" action, which depends on the default PDF viewer. If printing fails,
  install SumatraPDF.

Notebooks, code, images and other types are reported as unsupported and skipped; for
those, ask the instructor how they want them printed.

Details and troubleshooting: [`lib/agents/knowledge/print_manual_review_knowledge.md`](../../lib/agents/knowledge/print_manual_review_knowledge.md).

<!-- canvas-toolbox:tools (generated from agent-packages/*/manifest.yaml by package_catalog.py: edit the manifests, not this table) -->
## Tools for this kind of work

What each tool does for the course, how it changes Canvas (from the course folder, directly, or in another course), and whether it asks the instructor first every time (a tool that changes Canvas asks before each change).

| Tool | What it does | How it changes Canvas | Asks first, every time |
|---|---|---|---|
| `grader_print.py` | Prints student work that needs a manual look, turning Word files into PDF first. | doesn't | yes |
<!-- /canvas-toolbox:tools -->
