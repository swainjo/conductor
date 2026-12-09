"""Offline checks for the workflow.md setup template (CON-32)."""

from __future__ import annotations

from pathlib import Path
import re

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "workflow.md"

_REQUIRED_HEADINGS = (
    "## Guiding Principles",
    "## Task Workflow",
    "### Standard Task Workflow",
    "### Task Correction & Plan Amendment Workflows",
    "### Phase Completion Verification and Checkpointing Protocol",
    "### Quality Gates",
    "### Finishing a Track",
    "## Definition of Done",
)

_STANDARD_WORKFLOW_STEPS = (
    "1.  **Select Task:**",
    "2.  **Mark In Progress:**",
    "3.  **Write Failing Tests (Red Phase):**",
    "4.  **Implement to Pass Tests (Green Phase):**",
    "5.  **Refactor (Optional but Recommended):**",
    "6.  **Verify Coverage:**",
    "7.  **Document Deviations:**",
    "8.  **Commit Code Changes:**",
    "9.  **Attach Task Summary with Git Notes:**",
    "10. **Get and Record Task Commit SHA:**",
    "11. **Commit Plan Update:**",
)


def _section(text: str, heading: str) -> str:
    """Return the body of a markdown section starting at ``heading``."""
    level = heading.split(" ", 1)[0]
    pattern = re.compile(
        rf"^{re.escape(heading)}\n(.*?)(?=^#{{1,{len(level)}}} |\Z)",
        re.MULTILINE | re.DOTALL,
    )
    match = pattern.search(text)
    assert match is not None, f"missing section: {heading}"
    return match.group(1)


def test_workflow_template_exists() -> None:
    """The workflow.md template ships with conductor-setup."""
    assert TEMPLATE.is_file(), f"missing template: {TEMPLATE}"


def test_workflow_template_preserves_parse_anchors() -> None:
    """Task markers, headings, checkpoint format, and steps stay intact."""
    text = TEMPLATE.read_text(encoding="utf-8")
    for marker in ("[ ]", "[~]", "[x]"):
        assert marker in text
    for heading in _REQUIRED_HEADINGS:
        assert heading in text
    assert "[checkpoint: <sha>]" in text

    workflow = _section(text, "### Standard Task Workflow")
    for step in _STANDARD_WORKFLOW_STEPS:
        assert step in workflow


def test_workflow_step_7_splits_tech_stack_state_from_log() -> None:
    """Step 7 keeps tech-stack.md current-state-only and logs dated notes."""
    text = TEMPLATE.read_text(encoding="utf-8")
    workflow = _section(text, "### Standard Task Workflow")
    step_7 = workflow.split("7.  **Document Deviations:**", 1)[1].split(
        "8.  **Commit Code Changes:**", 1
    )[0]

    assert "tech-stack.md" in step_7
    assert "now is" in step_7
    assert "current state only" in step_7
    assert "never\n        carries dated notes" in step_7 or (
        "never carries dated notes" in step_7
    )
    assert "conductor/tech-stack-log.md" in step_7
    assert "dated note" in step_7
    assert "what changed, why, and the issue" in step_7


def test_workflow_finishing_a_track_covers_all_five_items() -> None:
    """Finishing a Track covers checkboxes, gates, policy, archive, product."""
    text = TEMPLATE.read_text(encoding="utf-8")
    finishing = _section(text, "### Finishing a Track")

    assert "plan.md" in finishing and "[x]" in finishing
    assert "quality gates" in finishing.lower()
    assert "changelog" in finishing.lower()
    assert "Done policy" in finishing
    assert "tracks.md" in finishing
    assert "conductor/archive/<track_id>/" in finishing
    assert "conductor-implement" in finishing
    assert "conductor-review" in finishing
    assert "product.md" in finishing
    assert "epic" in finishing.lower()


def test_workflow_changelog_in_quality_gates_and_definition_of_done() -> None:
    """Changelog checks appear in both Quality Gates and Definition of Done."""
    text = TEMPLATE.read_text(encoding="utf-8")
    quality_gates = _section(text, "### Quality Gates")
    definition_of_done = _section(text, "## Definition of Done")

    expected_gate = (
        "-   [ ] User-visible changes have an entry in the project's "
        "changelog in the same pull request (where the project keeps one)"
    )
    expected_dod = (
        "10. User-visible changes have a changelog entry in the same pull "
        "request (where the project keeps one)"
    )

    assert expected_gate in quality_gates
    assert expected_dod in definition_of_done
