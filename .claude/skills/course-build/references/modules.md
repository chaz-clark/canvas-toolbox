# Module settings and module names

**Read this when** a request touches prerequisites, completion settings or a module's name.

- **Module settings go through the course folder** (#956): each module's `_module.json`
  holds its `prerequisites` (module titles), `require_sequential_progress`,
  `requirement_mode` and each item's `completion_requirement`. Change them there, and
  the course's update sends them and reads them back. Canvas answers 200 and drops a
  later module as a prerequisite, a graded requirement on an ungraded item, and
  "complete one" in most courses (L62), so the update doesn't send the first two
  ("Not tried", with the reason) and reports the third as "Not done". `--pull
  <module>/_module.json` brings one module's settings back from Canvas.
- **Rename a module through the course folder**: change `"title"` in its `_module.json`
  and update Canvas (`canvas_sync.py --update <module folder>/_module.json`). The
  status check lists it as `[Module title]`. The update sends it after every module's
  settings, reads it back, and says Done / Not done / Unsure / Not tried. It isn't
  tried when another module has that title or one that differs only in punctuation or
  capitals (an update of the Blueprint couldn't tell them apart), or when
  the module was renamed in Canvas since the last refresh (`--overwrite` on the
  instructor's say-so). Afterwards refresh the course (`canvas_refresh.py`): the
  refresh moves the module's folders in the Canvas copy and the course text to the
  name the new title gives, files and all, as it does for a module renamed in Canvas.
  Then run `course_quality_check.py`. A prerequisite in another module's file may
  name the module by its new title in the same update, and a chain of renames (Week 2
  to Week 3, Week 1 to Week 2) goes through one update and one refresh.
  A rename in the Master doesn't reach the Blueprint: updating the Blueprint from the
  Master finds each module by title and skips one it can't find, saying whether it has
  another title there or isn't there. To give the Blueprint's module the Master's title:
  `blueprint_copy.py --rename-module "<the Master's title>"` (repeatable) previews it;
  show the instructor, and after their yes run the line it prints. Only the title changes.
  For a chain, name first the one whose new title is free. Then refresh the Blueprint copy
  (`blueprint_sync.py --pull`) before updating the Blueprint from the Master
  (`blueprint_sync.py --update`).

- `module_settings_sync`'s `--yes` skips only its typed confirmation; the course check
  still runs (2.7.2). In the course folder for its course, `--apply` writes the plan
  into each matched module's `_module.json` and updates Canvas with it (#957). It
  stops first, sending nothing, if those modules have settings changes not yet in
  Canvas, if they were changed in Canvas since the last refresh, or if the folder
  doesn't keep their settings yet (refresh first). A module whose update didn't fully
  land gets Canvas's settings back in its file. It writes directly, and says why, for
  the Blueprint or a Course Section, for modules the folder can't hold (two sharing a
  folder, or a prerequisite title two modules share), and for renaming items
  (`--rename-match`; refresh afterwards). "Complete one" -> "complete all" is made in
  Canvas except in Canvas Career courses; the plan says so (#958).
