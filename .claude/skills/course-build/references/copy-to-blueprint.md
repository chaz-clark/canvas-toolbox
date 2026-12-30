# Copying items from the Master to the Blueprint

**Read this when** an item in the Master should be in the Blueprint too: a new one, a Classic
Quiz with its questions, or everything that's missing or different.

`blueprint_copy.py` uses Canvas's own course copy (#1122). `blueprint_sync.py --update` only
changes the text, settings and dates of items the Blueprint has, never a quiz's questions.

1. **The course folder first.** Update the Master in Canvas: the copy takes what's in Canvas.
2. **Preview:** `blueprint_copy.py --title "<exact title>"` (repeatable), `--module "<title>"`, or
   `--all-changed`. It changes nothing.
3. **Tell the instructor, in plain words, everything it lists,** and get their yes:
   - what will be added, and what will replace the Blueprint's version. A change made only in
     the Blueprint to such an item is lost
   - quiz questions it will **delete** from the Blueprint
   - what isn't copied: an item the Blueprint has under the same title that no copy brought
     (`--second-copy "<title>"` only when they ask for a second one), New Quizzes, text headers,
     links and files in a module
   - what's in the Blueprint but no longer in the Master, and modules with another title. Those
     stay; to take an item out of a module, `module_item_move.py --course-id <Blueprint>`; to
     give a module the Master's title, `--rename-module "<the Master's title>"`, by itself
4. **Run the line it prints,** with `--apply --plan <code>`. If a course changed since, it stops:
   show them the new preview.
5. **Report each item** it reads back: done, or what isn't right.
6. Refresh the Blueprint copy (`blueprint_sync.py --pull`).

**⚠ Hidden work and the Course Sections.** When the tool names items assigned to no one, tell the
instructor before they update the Course Sections, and follow [hidden-work.md](hidden-work.md).

**When it stops partway,** preview again. It shows what's still different, and copying again adds
nothing twice.
