"""Tests: scripts/codex_ran.py says which changed tools a practice check in Codex never ran."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import codex_ran as cr  # noqa: E402

RUN = "uv run python canvas-toolbox/lib/tools/"


def _log(folder, *calls):
    lines = [{"type": "session_meta", "payload": {"cwd": str(folder)}}]
    for n, (command, said) in enumerate(calls):
        lines += [{"payload": {"type": "custom_tool_call", "call_id": n, "input": f"exec({{cmd:{json.dumps(command)}}})"}},
                  {"payload": {"type": "custom_tool_call_output", "call_id": n, "output": said}}]
    return "\n".join(map(json.dumps, lines))


DONE = [{"type": "input_text", "text": "Script completed\nOutput: fake"}]


def test_only_a_finished_run_counts(tmp_path):
    log = _log(tmp_path, (f"{RUN}assign_to_dates.py --due 2027-01-24 --apply", DONE),
               ("sed -n 1,80p canvas-toolbox/lib/tools/canvas_change_plan.py", DONE),       # only looked at
               (f"{RUN}canvas_shell_create.py --publish quiz --apply", "aborted by user"))   # cancelled
    assert cr.runs(log, tmp_path) == [("assign_to_dates.py", ("--due", "--apply"))]


def test_another_folders_session_doesnt_count(tmp_path):
    assert cr.runs(_log(tmp_path / "other", (f"{RUN}assign_to_dates.py", DONE)), tmp_path) == []


def test_a_changed_tool_that_never_ran_is_named():
    ran = [("assign_to_dates.py", ("--apply",))]
    text, code = cr.report(["assign_to_dates.py", "canvas_change_plan.py"], ran)
    assert code == 1 and "NEVER RAN  canvas_change_plan.py" in text and "ran      assign_to_dates.py: --apply" in text
    assert cr.report(["assign_to_dates.py"], ran)[1] == 0


def test_values_are_never_printed(tmp_path):
    log = _log(tmp_path, (f"{RUN}assign_to_dates.py --title-prefix 'Fake essay' --apply", DONE))
    assert "Fake" not in cr.report(["assign_to_dates.py"], cr.runs(log, tmp_path))[0]
