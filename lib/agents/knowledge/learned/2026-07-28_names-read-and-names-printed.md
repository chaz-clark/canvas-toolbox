---
name: names-read-and-names-printed
description: The three times a student's name reached the conversation, two by reading a local-only file and one by printing a name from a file that may be read. Why the privacy rules cover both directions.
version: "1.0"
author: chaz-clark
license: MIT
metadata:
  topic: ferpa
  precipitating-event: 2026-07-01, 2026-07-02 and 2026-07-28
  affects: every session that touches grading files
---

# Names get out two ways: reading and printing

- **2026-07-01 and 2026-07-02, reading:** an agent read (`head`) `.deid_master.csv` and showed
  a name. `grade_guardian` now blocks it.
- **2026-07-28, printing:** an agent read names from a working file it was allowed to read, and
  printed them next to grades. No read rule can catch that.

**Suggested rule:** being allowed to read a name never makes you allowed to print one. Before
sending anything about a student, check one thing: is there a name next to an evaluation?
