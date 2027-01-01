"""_saved_match.py: is a saved match for the course a tool is about to compare or change?

`course_mirror.py` and `blueprint_sync.py` save which items match, with the other course's item
IDs and page addresses. Used on another course, those IDs could reach the wrong item.
"""
from __future__ import annotations

import sys


def stop_unless_for(made_for: object, course_id: str, tool: str) -> None:
    """Exit 1, with nothing sent, unless the match was made for `course_id`."""
    if str(made_for or "") == str(course_id):
        return
    was = f"course {made_for}" if made_for else "a course it doesn't name"
    print(f"Nothing was changed. The saved match is for {was}, and this folder is now set to course {course_id}. "
          f"Run {tool} --pull to match that one.")
    sys.exit(1)
