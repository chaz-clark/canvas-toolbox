"""Tests for grader_prep_answer_key — pure text/notebook processing helpers."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from grader_prep_answer_key import scrub_secrets, src, text_outputs


# ---------------------------------------------------------------------------
# scrub_secrets
# ---------------------------------------------------------------------------

def test_scrub_secrets_no_secrets():
    text = "This notebook analyzes data."
    result, count = scrub_secrets(text)
    assert result == text
    assert count == 0


def test_scrub_secrets_email():
    text = "Contact instructor@example.com with questions."
    result, count = scrub_secrets(text)
    assert "instructor@example.com" not in result
    assert "[REDACTED]" in result
    assert count >= 1


def test_scrub_secrets_api_key_prefix():
    text = "token = ghp_abc123faketoken"
    result, count = scrub_secrets(text)
    assert "ghp_abc123faketoken" not in result
    assert "[REDACTED-SECRET]" in result
    assert count >= 1


def test_scrub_secrets_assignment_pattern():
    # SECRET_ASSIGN_RE requires a quoted value: token = "mysecret123"
    text = 'api_key = "mysecret123"\nDATA_PATH=/data'
    result, count = scrub_secrets(text)
    assert "mysecret123" not in result
    assert count >= 1


def test_scrub_secrets_multiple():
    text = "token = ghp_abc AND email@test.com"
    result, count = scrub_secrets(text)
    assert count >= 2


# ---------------------------------------------------------------------------
# src — extract source from a notebook cell
# ---------------------------------------------------------------------------

def test_src_string():
    cell = {"source": "x = 1 + 2"}
    assert src(cell) == "x = 1 + 2"


def test_src_list():
    cell = {"source": ["line 1\n", "line 2\n"]}
    assert src(cell) == "line 1\nline 2\n"


def test_src_empty():
    cell = {}
    assert src(cell) == ""


def test_src_none():
    cell = {"source": None}
    assert src(cell) == ""


# ---------------------------------------------------------------------------
# text_outputs — extract readable text from code cell outputs
# ---------------------------------------------------------------------------

def test_text_outputs_stream():
    cell = {
        "outputs": [{"output_type": "stream", "text": "Hello\n"}]
    }
    assert text_outputs(cell) == "Hello"


def test_text_outputs_stream_list():
    cell = {
        "outputs": [{"output_type": "stream", "text": ["Hello\n", "World\n"]}]
    }
    result = text_outputs(cell)
    assert "Hello" in result
    assert "World" in result


def test_text_outputs_execute_result():
    cell = {
        "outputs": [{
            "output_type": "execute_result",
            "data": {"text/plain": "42"},
        }]
    }
    assert text_outputs(cell) == "42"


def test_text_outputs_error():
    cell = {
        "outputs": [{
            "output_type": "error",
            "ename": "ValueError",
            "evalue": "bad value",
        }]
    }
    result = text_outputs(cell)
    assert "ValueError" in result
    assert "bad value" in result


def test_text_outputs_no_outputs():
    cell = {"outputs": []}
    assert text_outputs(cell) == ""


def test_text_outputs_missing_key():
    assert text_outputs({}) == ""


def test_text_outputs_truncated():
    # Very long output should be truncated with ellipsis
    cell = {
        "outputs": [{"output_type": "stream", "text": "x" * 5000}]
    }
    result = text_outputs(cell)
    assert result.endswith("…(truncated)")
