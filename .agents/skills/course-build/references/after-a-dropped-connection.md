# What each tool says after a dropped connection

**Read this when** a run ended with "Not done" or "Unsure", or stopped because Canvas didn't answer.

The tools below count calls that got no answer, or items for the ones that send several
calls per item; the stop rule in the skill is the same. "Steps 1–3" are the skill's
"Dropped connections" steps.

`canvas_sync` does steps 1–3 itself since 2.15.0 (#445). It retries a read or an
update through a dropped connection, printing one "trying again" line per pause. It
never re-sends a create that may have reached Canvas. Its closing lines tell you what to say:
- **"Not done: N file(s)"**: those updates didn't go through. They stay marked as changed, and
  an update is safe to repeat, so running the update again sends only those.
- **"Unsure: N create(s)"**: Canvas may have made them before the connection dropped.
  Check Canvas (match by title) before running them again, or they may be duplicated.

Since 2.15.4, a file upload (`canvas_sync --upload`, and `sync_to_new` when it uploads
from local files) also sends the file again after a dropped connection. Canvas replaces
the earlier copy (same name, same folder), so a file never appears twice.

Since 2.21.1, `blueprint_sync --update` (master → blueprint) also retries through a
dropped connection and ends with **"Not done"** and **"Unsure"** lists, but its Unsure
advice differs from `canvas_sync`'s: **both lists are safe to run again** as they are.
Its only creates are a new page and its link into a module. When a reply to one is
cut, it looks for it (the page by title, the link in its module) after 5 and 20 seconds
instead of sending it again, and the next run looks first too, so nothing is made
twice. It follows the skill's stop rule, and lists what it didn't try.

Since 2.21.2, the peer review tools do the same. `peer_review_setup` looks for a
create whose reply was cut (the assignment by title, the rubric on the assignment)
instead of sending it again; on **Unsure** the same command is safe to run again.
`peer_review_assign` doesn't send a pairing again after a lost reply; its closing line
counts what's in Canvas from a read-back. It stops after 3 pairings in a row get no
answer, and says so if it couldn't read the pairings back. Running it again is always
safe: existing pairs are skipped, and Canvas gives back the same pairing (L45).

`group_set_random` sends nothing twice. Cut off while making a new set, it puts nobody in a
group and says to delete the unfinished set in Canvas before trying again. Cut off while
placing students, it counts who is in a group from a read-back, stops after 3 in a row get no
answer, and gives the `--add-unplaced` options for the rest: that run adds only students
without a group.

Since 2.21.3, `grading_scheme_setup` does the same. Canvas can't edit a scheme, so a
create whose reply was cut is looked for by title, never sent again; on **Unsure**
the same command is safe to run again. If it can't check for an existing scheme, or
can't count the scored work on an assignment it was asked to attach, it stops before
changing anything that depends on that check.
