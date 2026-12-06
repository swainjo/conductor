"""Offline checks for the Linear-first setup template."""

from __future__ import annotations

from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "linear.md"

_REQUIRED_PLACEHOLDERS = (
    "{{WORKSPACE}}",
    "{{TEAM_NAME}}",
    "{{TEAM_ID}}",
    "{{PREFIX}}",
    "{{SURFACE_EXAMPLE_NAME}}",
    "{{SURFACE_EXAMPLE_PATH}}",
)


def test_linear_template_exists():
    """The template file ships with the skill."""
    assert TEMPLATE.is_file(), f"missing template: {TEMPLATE}"


def test_linear_template_has_required_placeholders():
    """Setup substitutes every placeholder, so each must be present."""
    text = TEMPLATE.read_text()
    missing = [t for t in _REQUIRED_PLACEHOLDERS if t not in text]
    assert not missing, f"missing placeholders: {missing}"


def test_linear_template_has_done_policy_row():
    """AC-3: a Done policy row with the default value explicit."""
    text = TEMPLATE.read_text()
    assert "| **Done policy** | `explicit` |" in text
    assert "`on-merge`" in text


def test_linear_template_fallback_names_transition_and_reconcile():
    """The Fallback paragraph points at the new scripts."""
    text = TEMPLATE.read_text()
    fallback = text.split("**Fallback:**", 1)[1].split("\n\n", 1)[0]
    assert "transition" in fallback
    assert "conductor_reconcile.py" in fallback


def test_linear_template_does_not_contain_secrets():
    """Templates never carry credentials."""
    text = TEMPLATE.read_text()
    assert "lin_api_" not in text
    assert "ghp_" not in text
