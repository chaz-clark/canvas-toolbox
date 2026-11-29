"""Tests — grader_fetch follows share URLs with --no-chain too (#537).

The share-URL step (grader_follow_share_url, #51) ran only inside the default
chain, after the --no-chain check. So `--no-chain --follow-share-urls always` did
nothing and said nothing, and a submission that was only a ChatGPT or Gemini link
went on to be de-identified and graded as a bare URL. The step only writes
*_external.md files into submissions_raw/, so it now runs right after the download,
before the chain is skipped or started.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import grader_fetch as gf  # noqa: E402


@pytest.fixture
def steps(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(gf, "_maybe_follow_share_urls",
                        lambda mode, cd: calls.append(("follow", mode)) or 0)
    monkeypatch.setattr(gf, "run_chain_step", lambda name, cmd: calls.append(name) or 0)
    monkeypatch.setattr(gf, "detect_adapter", lambda raw: "text")
    raw = tmp_path / "submissions_raw"
    raw.mkdir()

    def go(no_chain=False, follow="auto", ok=1, skipped=0):
        args = SimpleNamespace(no_chain=no_chain, deid_adapter="auto", follow_share_urls=follow)
        return gf._after_download(args, tmp_path, raw, "ds", ok, skipped, 0)
    return calls, go


def test_no_chain_still_follows_share_urls(steps, capsys):
    calls, go = steps
    assert go(no_chain=True, follow="always") == 0
    assert calls == [("follow", "always")]
    assert "Chain skipped" in capsys.readouterr().out


def test_no_chain_follows_in_auto_mode_too(steps):
    calls, go = steps
    go(no_chain=True)
    assert calls == [("follow", "auto")]


def test_never_means_never(steps):
    calls, go = steps
    go(no_chain=True, follow="never")
    assert calls == []


def test_the_full_chain_follows_first_then_deidentifies(steps):
    calls, go = steps
    assert go() == 0
    assert calls == [("follow", "auto"), "deidentify (text)", "name_leak_check"]


def test_a_failed_follow_stops_before_anything_else(steps, monkeypatch):
    calls, go = steps
    monkeypatch.setattr(gf, "_maybe_follow_share_urls", lambda mode, cd: 3)
    assert go(no_chain=True) == 3
    assert calls == []


def test_nothing_fetched_follows_nothing(steps):
    calls, go = steps
    go(no_chain=True, ok=0, skipped=0)
    assert calls == []
