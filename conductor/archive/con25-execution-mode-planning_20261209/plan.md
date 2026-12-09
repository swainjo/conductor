**Linear:** [CON-25](https://linear.app/happy-stay-days/issue/CON-25/execution-mode-planning-triage-route-conductor-tracks-across)

# Plan: Execution-mode planning & triage (epic track)

The CON-25 description is the spec (FR-1..FR-5, AC-1..AC-8). One phase per
sub-issue, ordered in three dependency waves: **Wave 1** (CON-26) freezes the
rubric and routing contract in `workflow.md`, **Wave 2** (CON-27, CON-28,
CON-29) implements disjoint skill/reference deliverables in parallel, and
**Wave 3** (CON-30) adds template/skill-text tests and `README.md`
documentation.

Test command:
`uv run --with pytest pytest skills/conductor-setup/tests/ skills/conductor-setup/assets/github/tests/ skills/conductor-setup/assets/linear/tests/`

Commit rule: keep `conductor/` and root `scripts/` edits in dedicated
`chore(conductor): ...` commits separate from plugin product paths (`skills/`,
`rules/`, `README.md`).

## Execution Mode

- **Selected Mode:** `epic-governor`
- **Coupling Class:** `Interface-Coupled` across waves (Wave 1 freezes `## Execution Mode Selection` in `skills/conductor-setup/assets/workflow.md` before Wave 2); `Disjoint` within Wave 2 (`skills/conductor-new-track/SKILL.md`, `skills/conductor-implement/SKILL.md`, and `skills/conductor-new-track/references/execution-modes.md` + `rules/conductor_antigravity.md`)
- **Rationale:** CON-25 is a Linear parent epic with 5 sub-issues (`CON-26`..`CON-30`) structured into sequential interface waves and a parallel Wave 2 with disjoint file ownership.

## Phase A (Wave 1): Execution-mode selection rubric in workflow.md (CON-26) [checkpoint: e5c8fcb]

- [x] Task: Add additive `## Execution Mode Selection` section to `skills/conductor-setup/assets/workflow.md` (FR-1, AC-1, AC-8) `e5c8fcb`
- [x] Task: Define coupling classes (`Disjoint`, `Interface-Coupled`, `Tightly Coupled`), 5-axis rubric (1–3 scale), and deterministic routing rules (`sequential`, `swarm`, `epic-governor`, `teamwork` + `[skip-interview]`) `e5c8fcb`
- [x] Task: Add mid-flight escalation/downgrade rules, anti-pattern guardrails, and `### Finishing a Track` close-out invariant while preserving all `workflow.md` parse anchors `e5c8fcb`
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md) `e5c8fcb`

## Phase B (Wave 2): Mode selection and mode-tailored plan.md in conductor-new-track (CON-27) [checkpoint: 7145135]

- [x] Task: Update `skills/conductor-new-track/SKILL.md` §2.3 to evaluate coupling, score the rubric, confirm mode with the user, emit `## Execution Mode`, and tailor `plan.md` per mode while preserving `- [ ]` checkboxes (FR-2, AC-2, AC-8) `7145135`
- [x] Task: Update `skills/conductor-new-track/SKILL.md` §2.5 step 8 with mode-aware next steps (no silent `/swarm` or `/teamwork` invocation; epic track check + **Finishing a Track** close-out) (AC-2, AC-5, AC-8) `7145135`
- [x] Task: Keep `conductor-new-track` §1.2 free of `tech-stack-log.md` and default `references/execution-modes.md` loading (AC-8) `7145135`
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md) `7145135`

## Phase C (Wave 2): Mode-aware plan reading and fallback handoff in conductor-implement (CON-28) [checkpoint: 6197c9e]

- [x] Task: Update `skills/conductor-implement/SKILL.md` §3.3 to inspect `## Execution Mode` (with backwards compatibility when absent and alias normalization) and pause with a single-choice confirmation before running non-sequential/unrecognized modes sequentially (FR-3, AC-3, AC-5) `6197c9e`
- [x] Task: Keep `skills/conductor-implement/SKILL.md` §5 and the archive step aligned with **Finishing a Track** close-out (`Done policy`-gated archival to `conductor/archive/<track_id>/`) across all modes (AC-8) `6197c9e`
- [x] Task: Keep `conductor-implement` §1.2 free of `tech-stack-log.md` and `references/execution-modes.md` (AC-8) `6197c9e`
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md) `6197c9e`

## Phase D (Wave 2): Harness capability mapping and Antigravity integration reference (CON-29) [checkpoint: c694d5d]

- [x] Task: Create on-demand `skills/conductor-new-track/references/execution-modes.md` mapping canonical modes to Antigravity (`Orchestrator`, `/swarm`, `epic-governor`, `/teamwork`, `/teamwork [skip-interview]`), Claude Code, Cursor, and Gemini CLI with graceful fallbacks (FR-4, AC-4) `c694d5d`
- [x] Task: Include pre-flight triage template and concrete `plan.md` examples for each mode preserving `- [ ]` checkboxes and **Finishing a Track** close-out (AC-4, AC-8) `c694d5d`
- [x] Task: Review `rules/conductor_antigravity.md` and add a concise mode-selection modal note only if needed without breaking existing `ask_question` contract `c694d5d`
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md) `c694d5d`

## Phase E (Wave 3): Workflow template tests and README documentation (CON-30) [checkpoint: 85afcde]

- [x] Task: Extend `skills/conductor-setup/tests/test_workflow_template.py` to assert `## Execution Mode Selection`, coupling classes, 5-axis rubric, canonical modes + `[skip-interview]`, escalation/guardrails, and unchanged parse anchors (FR-5, AC-6, AC-8) `85afcde`
- [x] Task: Verify `references/execution-modes.md` existence and on-demand-only loading / `conductor-new-track` & `conductor-implement` mode behavior in `skills/conductor-setup/tests/` (AC-6, AC-8) `85afcde`
- [x] Task: Update `README.md` to document Execution Mode Selection in `conductor-new-track` and integration with Orchestrator (`sequential`), `/swarm`, `epic-governor`, and `/teamwork` (FR-5, AC-7) `85afcde`
- [x] Task: Run full `pytest` suite and confirm 0 failures (AC-6) `85afcde`
- [x] Task: Phase Verification & Checkpoint (Refer to workflow.md) `85afcde`

## Close-out

- [ ] Task: Review gate: **linear-review** / **conductor-review** across sub-issues (`CON-26`..`CON-30`) plus epic seam pass; fix rounds
- [ ] Task: Push branch and open PR (deferred per `ORIGINAL_REQUEST.md` R3), post finish comments, and complete **Finishing a Track** close-out checks (quality gates, changelog check, archive only when `Done policy` authorizes closing)
- [ ] Task: Mark **CON-25** Done in Linear per `Done policy`
