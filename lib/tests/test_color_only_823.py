"""#823: the color-only check reads the text's own color, and only a clear
warning-like color counts; a white card holding "must" isn't a finding."""
from __future__ import annotations

import sys
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import accessibility_audit as aa  # noqa: E402


def _found(style: str, text: str = "You must bring water.") -> int:
    html = f'<div style="{style}"><p>{text}</p></div>'
    return len(aa.check_color_only_signaling(BeautifulSoup(html, "html.parser"), "test"))


def test_a_background_color_is_not_the_text_color():
    assert _found("background-color: #ffffff;") == 0
    assert _found("background-color:#ffffff; color: #000000;") == 0
    assert _found("background-color: red;") == 0


def test_white_near_white_grey_and_blue_text_are_not_signals():
    for c in ("#ffffff", "#fff", "#fff9f6", "#ffeeee", "#333", "gray", "#1a73e8", "rgb(255,255,250)"):
        assert _found(f"color: {c}") == 0, c


def test_red_orange_yellow_and_green_text_are():
    for c in ("red", "#ff0000", "#f00", "#c00", "#d9534f", "orange", "#ff9900", "#28a745",
              "rgb(220, 20, 60)", "rgba(255,0,0,0.9)", "#ff0000 !important"):
        assert _found(f"color: {c}") == 1, c


def test_a_non_color_indicator_still_clears_it():
    assert _found("color: red", "REQUIRED: you must bring water.") == 0
