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


def test_status_skill_checks_finished_tracks_and_new_drift_keys():
    """conductor-status flags unarchived finished tracks and CON-31 drift."""
    text = _read("conductor-status", "SKILL.md")
    assert "### 2.3a Finished Tracks Not Archived" in text
    assert "file-only mode" in text
    assert "at least one `[x]` task box" in text
    assert "zero `[ ]` or `[~]` task boxes" in text
    assert "archive this track" in text
    assert (
        "git mv conductor/tracks/<dir_name> conductor/archive/<dir_name>"
        in text
    )
    assert "finished_track_not_archived" in text
    assert "epics_without_track" in text


def test_review_skill_aligns_done_policy_and_archives():
    """conductor-review aligns Done policy and gates track archival."""
    text = _read("conductor-review", "SKILL.md")
    assert "Never set Linear **Done** unless" not in text
    assert "Never **close** the GitHub issue unless" not in text
    assert "authorized by `Done policy`" in text
    assert "### 3.3 Track Cleanup" in text
    assert "Done Policy Gate" in text
    assert (
        "git mv conductor/tracks/<dir_name> conductor/archive/<dir_name>"
        in text
    )
    assert "chore(conductor): Archive track '<track_id>'" in text


def test_implement_skill_archives_when_closing_directly():
    """conductor-implement includes Done-policy-gated archival at close-out."""
    text = _read("conductor-implement", "SKILL.md")
    assert "Archive Track" in text
    assert "Done policy" in text
    assert (
        "git mv conductor/tracks/<dir_name> conductor/archive/<dir_name>"
        in text
    )
    assert "chore(conductor): Archive track '<track_id>'" in text


def test_readme_documents_archiving_and_reconciler_drift():
    """README documents engine archival and CON-31 reconciler drift keys."""
    readme = (SKILLS.parent / "README.md").read_text(encoding="utf-8")
    assert "conductor/archive/<track_id>/" in readme
    assert "finished tracks left" in readme
    assert "epics lacking an epic track" in readme
    assert "subIssues" in readme
    assert "subIssuesSummary" in readme


def test_setup_skill_creates_and_links_tech_stack_log():
    """CON-32: conductor-setup writes tech-stack-log.md and links it."""
    text = _read("conductor-setup", "SKILL.md")
    assert "conductor/tech-stack-log.md" in text
    assert "-   [Tech Stack Log](./tech-stack-log.md)" in text
    tech_stack_pos = text.index("-   [Tech Stack](./tech-stack.md)")
    tech_log_pos = text.index("-   [Tech Stack Log](./tech-stack-log.md)")
    assert tech_log_pos > tech_stack_pos


def test_context_loading_skills_exclude_tech_stack_log():
    """CON-32: context-loading skills keep tech-stack-log.md out of loads."""
    for skill in (
        "conductor-implement",
        "conductor-new-track",
        "conductor-review",
        "conductor-status",
        "goldfish-review",
    ):
        text = _read(skill, "SKILL.md")
        assert "tech-stack.md" in text, skill
        assert "tech-stack-log.md" not in text, skill


def test_readme_documents_tech_stack_log_and_migration():
    """CON-32: README documents tech-stack-log.md and splitting notes."""
    readme = (SKILLS.parent / "README.md").read_text(encoding="utf-8")
    assert "conductor/tech-stack-log.md" in readme
    assert "now is" in readme
    assert "[Tech Stack Log](./tech-stack-log.md)" in readme
    assert "Migrating an existing `tech-stack.md`" in readme


def test_execution_modes_reference_exists_and_is_on_demand_only():
    """CON-29: execution-modes.md exists and stays out of default loads."""
    ref = (
        SKILLS
        / "conductor-new-track"
        / "references"
        / "execution-modes.md"
    )
    assert ref.is_file(), f"missing reference: {ref}"

    ref_text = ref.read_text(encoding="utf-8")
    assert "Strictly On-Demand Reference" in ref_text
    for term in (
        "sequential",
        "swarm",
        "epic-governor",
        "teamwork",
        "teamwork [skip-interview]",
        "Orchestrator",
        "/swarm",
        "/teamwork",
        "Claude Code",
        "Cursor",
        "Gemini CLI",
        "Pre-Flight Triage",
        "- [ ]",
        "### Finishing a Track",
    ):
        assert term in ref_text

    for skill in (
        "conductor-implement",
        "conductor-review",
        "conductor-status",
        "goldfish-review",
    ):
        text = _read(skill, "SKILL.md")
        assert "execution-modes.md" not in text, skill

    new_track = _read("conductor-new-track", "SKILL.md")
    default_load_part = new_track.split("### 2.1a", 1)[0]
    assert "execution-modes.md" not in default_load_part
    assert "on-demand only" in new_track


def test_new_track_skill_covers_execution_modes_and_checkboxes():
    """CON-27: conductor-new-track covers modes, checkboxes, no auto-run."""
    text = _read("conductor-new-track", "SKILL.md")
    assert "## Execution Mode Selection" in text
    assert "## Execution Mode" in text
    for mode in (
        "sequential",
        "swarm",
        "epic-governor",
        "teamwork",
        "[skip-interview]",
    ):
        assert mode in text
    assert "retain standard `- [ ]` task checkboxes" in text
    assert "single-choice" in text
    assert "conductor/tracks/*/metadata.json" in text
    assert "Never silently invoke `/swarm` or `/teamwork`." in text
    assert "Finishing a Track" in text


def test_implement_skill_checks_execution_mode_and_confirms_override():
    """CON-28: conductor-implement checks mode and pauses before editing."""
    text = _read("conductor-implement", "SKILL.md")
    assert "## Execution Mode" in text
    assert "Selected Mode" in text
    assert "`Orchestrator`" in text
    assert "`/swarm`" in text
    assert "`/teamwork`" in text
    assert "single-choice confirmation question" in text
    assert "Pause before editing any code" in text
    assert "Override:" in text
    assert "Unrecognized `Selected Mode`" in text
    assert "silently invoke `/swarm` or `/teamwork`" in text
    assert "### Finishing a Track" in text


def test_readme_documents_execution_mode_selection():
    """CON-30: README documents execution-mode selection and pairings."""
    readme = (SKILLS.parent / "README.md").read_text(encoding="utf-8")
    for expected in (
        "Execution Mode Selection",
        "## Execution Mode",
        "Orchestrator",
        "`sequential`",
        "`/swarm`",
        "`epic-governor`",
        "`/teamwork`",
        "`[skip-interview]`",
        "skills/conductor-new-track/references/execution-modes.md",
        "Finishing a Track",
    ):
        assert expected in readme
