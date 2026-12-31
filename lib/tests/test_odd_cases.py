"""The dates tools on the shared odd cases: work someone can still submit is never called closed."""
import sys
from pathlib import Path

import pytest
from odd_cases import ASSIGNMENTS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import assign_to_dates as atd  # noqa: E402
import assign_to_report  # noqa: E402
import course_quality_check as cqc  # noqa: E402


@pytest.mark.parametrize("case", ASSIGNMENTS)
def test_who_can_still_submit(case, monkeypatch):
    work, who = ASSIGNMENTS[case]
    assert (atd.never_closes(work), not atd.never_closes(work) and atd.open_for_some(work)) \
        == (who == "class", who == "some")
    monkeypatch.setattr(assign_to_report, "_get", lambda *a: {"end_at": None})
    monkeypatch.setattr(assign_to_report, "_get_all", lambda url, *a: [] if url.endswith("quizzes") else [work])
    assert bool(cqc._still_open_after_term("1")) == (who is not None)
