"""Publish or unpublish a module, and only the module (L2, #1128).

Canvas reads `module[published]`. It ignores `module[workflow_state]` and still answers OK, so
two tools reported a change that never happened. Without `skip_content_tags`, Canvas publishes
or unpublishes everything in the module with it."""
from __future__ import annotations


UNSURE = "it couldn't be read back from Canvas"


def form(published: bool) -> dict:
    """The form fields to send."""
    return {"module[published]": str(bool(published)).lower(), "module[skip_content_tags]": "true"}


def problem(module, published: bool) -> str:
    """Why the module, read back from Canvas, isn't as wanted; "" when it is."""
    if not isinstance(module, dict) or "published" not in module:
        return UNSURE
    return "" if bool(module["published"]) == bool(published) else "Canvas answered OK, but didn't change it"
