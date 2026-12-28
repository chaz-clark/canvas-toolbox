"""A long skill is split into SKILL.md and reference files that say when to read them (#1061)."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPLIT = ["grading"]


@pytest.mark.parametrize("skill", SPLIT)
def test_the_main_file_is_short_and_states_its_goal(skill):
    text = (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) < 500 and "**Goal:**" in text


@pytest.mark.parametrize("skill", SPLIT)
def test_every_reference_is_listed_and_says_when_to_read_it(skill):
    folder = ROOT / "skills" / skill
    table = folder.joinpath("SKILL.md").read_text(encoding="utf-8").split("## Read more only when you need it")[1].split("\n## ")[0]
    files = {p.name for p in (folder / "references").glob("*.md")}
    assert files and files == set(re.findall(r"\]\(references/([\w-]+\.md)\)", table))
    for name in files:
        assert (folder / "references" / name).read_text(encoding="utf-8").split("\n\n")[1].startswith("**Read this when** ")


@pytest.mark.parametrize("skill", SPLIT)
def test_its_links_open(skill):
    for page in (ROOT / "skills" / skill).rglob("*.md"):
        for link in re.findall(r"\]\((?!https?:|#)([^)#]+)", page.read_text(encoding="utf-8")):
            assert (page.parent / link).exists(), f"{page.name}: {link}"


@pytest.mark.parametrize("words", [
    # each stops something reaching a student, so an agent that opens no reference still reads it
    "never skip it", "stop and wait\n   for the instructor's reply", "You\ncannot answer either for them",
    "Never add either on your own", "Never clear", "never type\n  a total", "Never default",
    "Never ask the instructor for de-id keys", "never reach for the API", "Disclosure is mandatory",
    "AI-drafted feedback always goes through `grader_push.py`", "never a custom `requests`/`curl`",
    "Never edit the points", "**never** read or\n  displayed", "will see the change straight away"])
def test_the_grading_gates_stay_in_the_main_file(words):
    text = (ROOT / "skills/grading/SKILL.md").read_text(encoding="utf-8").lower()
    assert " ".join(words.lower().split()) in " ".join(text.split())
