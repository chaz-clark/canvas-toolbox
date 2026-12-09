"""Tests for _migrate_agent_to_yaml — MD+JSON -> MD+YAML frontmatter (tmp dirs, no repo writes)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

import _migrate_agent_to_yaml as mig


@pytest.fixture
def agents_dir(tmp_path, monkeypatch):
    """Point the module's `Path(__file__).parent.parent / 'agents'` at tmp_path."""
    (tmp_path / "tools").mkdir()
    (tmp_path / "agents").mkdir()
    monkeypatch.setattr(mig, "__file__", str(tmp_path / "tools" / "_migrate_agent_to_yaml.py"))
    return tmp_path / "agents"


def _write(agents_dir, name, data, md="# Body\n"):
    (agents_dir / f"{name}.json").write_text(json.dumps(data))
    (agents_dir / f"{name}.md").write_text(md)


def _frontmatter(text):
    assert text.startswith("---\n")
    fm, _, rest = text[4:].partition("\n---\n")
    return yaml.safe_load(fm), rest


def test_missing_json(agents_dir, capsys):
    (agents_dir / "a.md").write_text("x")
    assert mig.migrate_agent("a") is False
    assert "a.json not found" in capsys.readouterr().out


def test_missing_md(agents_dir, capsys):
    (agents_dir / "a.json").write_text("{}")
    assert mig.migrate_agent("a") is False
    assert "a.md not found" in capsys.readouterr().out


def test_minimal_agent_defaults(agents_dir):
    _write(agents_dir, "a", {})
    assert mig.migrate_agent("a") is True
    out = (agents_dir / "a.yaml.md").read_text()
    fm, rest = _frontmatter(out)
    assert fm["name"] == "a"
    assert fm["version"] == "3.1" and fm["complexity"] == "standard"
    assert fm["agent_type"] == "workflow"
    assert "runtime_data" not in fm
    assert "Runtime Configuration" not in out
    assert rest.strip() == "# Body"
    # original md untouched
    assert (agents_dir / "a.md").read_text() == "# Body\n"


def test_metadata_mapped(agents_dir):
    _write(agents_dir, "a", {
        "_metadata": {"description": "meta desc", "last_updated": "2026-01-01",
                      "agent_details": {"version": "4.0", "complexity": "high"}},
        "agent_type": {"type": "audit"},
    })
    mig.migrate_agent("a")
    fm, _ = _frontmatter((agents_dir / "a.yaml.md").read_text())
    assert fm["version"] == "4.0" and fm["complexity"] == "high"
    assert fm["description"] == "meta desc" and fm["last_updated"] == "2026-01-01"
    assert fm["agent_type"] == "audit"


def test_primary_data_adds_runtime_sections(agents_dir):
    _write(agents_dir, "a", {"primary_data": {
        "audit_rules": {"r1": True}, "byui_standards": {"s1": 1}}})
    mig.migrate_agent("a")
    out = (agents_dir / "a.yaml.md").read_text()
    fm, _ = _frontmatter(out)
    assert fm["runtime_data"] == {"audit_rules": "see_runtime_configuration",
                                  "byui_standards": "see_runtime_configuration"}
    assert "### Audit Rules" in out and "r1: true" in out
    assert "### BYUI Standards" in out and "s1: 1" in out
    assert "### LLM Agent Configuration" not in out


def test_llm_agent_adds_llm_config(agents_dir):
    _write(agents_dir, "a", {"implementation": {"llm_agent": {"model": "x"}}})
    mig.migrate_agent("a")
    out = (agents_dir / "a.yaml.md").read_text()
    fm, _ = _frontmatter(out)
    assert fm["runtime_data"] == {"llm_config": "see_runtime_configuration"}
    assert "### LLM Agent Configuration" in out and "model: x" in out


def test_primary_and_llm_merge_runtime_data(agents_dir):
    _write(agents_dir, "a", {"primary_data": {}, "implementation": {"llm_agent": {}}})
    mig.migrate_agent("a")
    fm, _ = _frontmatter((agents_dir / "a.yaml.md").read_text())
    assert set(fm["runtime_data"]) == {"audit_rules", "byui_standards", "llm_config"}


def test_main_usage_error(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["x"])
    import runpy
    with pytest.raises(SystemExit) as e:
        runpy.run_path(str(Path(__file__).parent.parent / "tools" / "_migrate_agent_to_yaml.py"),
                       run_name="__main__")
    assert e.value.code == 1
    assert "Usage" in capsys.readouterr().out
