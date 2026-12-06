**Linear:** [CON-9](https://linear.app/happy-stay-days/issue/CON-9/tracker-source-of-truth-hardening-always-on-rule-one-shot-transition)

# Plan: Tracker source-of-truth hardening (epic track)

The CON-9 description is the spec (FR-1..FR-5, AC-1..AC-12). One phase per
sub-issue; phases are split by file ownership so they can be built in parallel.
Test command:
`uv run --with pytest --with pytest-cov pytest skills/conductor-setup/tests/ skills/conductor-setup/assets/github/tests/ skills/conductor-setup/assets/linear/tests/ --cov=skills/conductor-setup --cov-report=term`

Commit rule (AC-12): a commit touching `conductor/` or root `scripts/` touches
no other path.

## Phase A: Always-on rule and installer (CON-15)

- [x] Task: Failing tests `skills/conductor-setup/tests/test_tracker_rule.py` (AC-1, AC-2)
- [x] Task: Add `rules/conductor_tracker_source_of_truth.md`
- [x] Task: Implement `skills/conductor-setup/scripts/tracker_rule.py`
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase B: Linear `transition` (CON-16)

- [x] Task: Failing tests in `assets/linear/tests/test_linear_cli.py` (AC-4, AC-5, AC-6, Blocked label mode)
- [x] Task: Implement `transition` in `assets/linear/scripts/linear_cli.py`
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase C: GitHub `transition` (CON-17)

- [x] Task: Failing tests `assets/github/tests/test_github_cli.py` (AC-6, AC-7)
- [x] Task: Implement `assets/github/scripts/github_cli.py`
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase D: Reconcile (CON-18)

- [x] Task: Failing tests `skills/conductor-setup/tests/test_conductor_reconcile.py` (AC-8 a–l)
- [x] Task: Implement `assets/scripts/conductor_reconcile.py`
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase E: Skill, template and README text (CON-19)

- [x] Task: Template tests + `Done policy` row in both tracker templates; Linear "Fallback" and `github.md` on-merge text (AC-3)
- [x] Task: `linear-issues` / `github-issues`: Hard rules per `Done policy`, "Standing authorisation", `transition` mentions; both `reference.md`: on-merge notes and "Close-out line" (AC-3, AC-10)
- [x] Task: `conductor-setup` SKILL.md: rule-install Yes/No step; script copy lists for both backends
- [x] Task: `conductor-status` SKILL.md: additive Drift step (AC-9)
- [x] Task: `README.md`: list the rule and the new commands
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase F: Fork-only wiring (CON-20)

- [x] Task: Copy `linear_cli.py` and `conductor_reconcile.py` byte-identical to root `scripts/`
- [x] Task: `conductor/linear.md` `Done policy` = `on-merge`; update `conductor/tech-stack.md`, `conductor/FORK.md` (path list + grep), `conductor/upstream-split-plan.md`
- [x] Task: Verify AC-11 (coverage) and AC-12 (`cmp`, no mixed commits)
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Close-out

- [x] Task: Review gate: **linear-review** per sub-issue plus epic seam pass; fix rounds
- [x] Task: Push branch, open PR to `swainjo/conductor` main, finish comments, set CON-9 and sub-issues In Review
- [ ] Task: Mark **CON-9** Done in Linear per `Done policy`
