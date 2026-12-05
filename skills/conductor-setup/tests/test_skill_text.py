"""Offline guards for literal skill text required by the CON-9 spec."""

from __future__ import annotations

from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2]
EXPLICIT = "When `Done policy` in `conductor/"
ON_MERGE = "When `Done policy` is `on-merge`"
STANDING = "### Standing authorisation"
CLOSE_OUT = "## Close-out line (no tracker access)"
RECONCILE = "python3 scripts/conductor_reconcile.py --workspace ."


def _read(*parts: str) -> str:
    """Return the text of a file under skills/."""
    return SKILLS.joinpath(*parts).read_text(encoding="utf-8")


def test_issue_skills_have_done_policy_paragraphs():
    """Both issue skills carry the explicit and on-merge paragraphs."""
    for skill in ("linear-issues", "github-issues"):
        text = _read(skill, "SKILL.md")
        assert EXPLICIT in text, skill
        assert "is `explicit`" in text, skill
        assert ON_MERGE in text, skill


def test_issue_skills_have_standing_authorisation():
    """Both issue skills carry the Standing authorisation section."""
    for skill in ("linear-issues", "github-issues"):
        assert STANDING in _read(skill, "SKILL.md"), skill


def test_issue_references_have_close_out_line():
    """Both reference.md files carry the Close-out line subsection."""
    for skill in ("linear-issues", "github-issues"):
        assert CLOSE_OUT in _read(skill, "reference.md"), skill


def test_status_skill_runs_reconcile():
    """conductor-status names the reconcile command line."""
    assert RECONCILE in _read("conductor-status", "SKILL.md")
