# New items, who sees a quiz, and moving items

**Read this when** you create, place, publish, hide or move an assignment, quiz, page or discussion.

New items are created **unpublished** and matched by **title**, never by id (#349):
`canvas_shell_create` makes one, `--place` puts it in modules, and `--publish` publishes
it once the instructor has checked it (2.21.15). When the course folder has the item
(after a refresh), `--publish` marks it published there and sends it with the course's
update (#920). It stops if the course folder has changes to the item that Canvas doesn't
have yet: update Canvas with those first, so students see what the instructor checked.
An item the course folder doesn't have yet (or a New Quiz) is published in Canvas
directly, and the run says so.

For a published Classic Quiz, `quiz_assign_to.py --title "Exact title" --clear`
previews and removes its current overrides, then keeps `only_visible_to_overrides`
on so nobody becomes assigned. Add repeatable `--student-id` or `--section-id` values
to assign selected students or sections later; existing overrides stay in place.
It stops only if Canvas lists Differentiated Assignments as a course feature that is
turned off; Canvas retired that switch in 2016, so it is normally not listed and Assign
To is always on. Every run previews the course and quiz, and `--apply` reads the
visibility, publication state, and targets back from Canvas.

**Order in a module.** A new or placed item goes last unless you say where: add
`--position N` (counting from 1, one `--module-id` at a time) to `--draft` or `--place`, so
it lands among its neighbors the first time. To reorder an item already there, use
`module_item_move.py` with its own module in both `--from-module` and `--to-module`, plus
`--position N`: one change, and the other items keep their order. Both previews name the
items it will sit between; tell the instructor those, not only the number (#1114). A plan's
steps don't take `--position` yet: place the item last in the plan, then move it.

To move an item to another module, `module_item_move.py --title "Exact item title"
--from-module "Module title or ID" --to-module "Module title or ID"` (optionally
`--position N`); `--remove` instead takes it out of the module and leaves its content in
the course. It stops unless exactly one item has that title in that module, and
`--apply` reads back where the item is. Updating Canvas from the course folder doesn't
change which module an item is in, so refresh from Canvas (`canvas_refresh.py`)
afterwards, then run `course_quality_check.py`.

**Page title collisions auto-suffix** `-2`/`-4` (L15).
