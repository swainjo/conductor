# Plan: Enforce goldfish-review on Linear & GitHub Epic/Issue Creation (CON-33)

**Linear Issue (Spec):** [CON-33](https://linear.app/happy-stay-days/issue/CON-33/enforce-goldfish-review-when-creating-linear-and-github-epics-and)

## Execution Mode
- **Coupling Class:** `Tightly Coupled`
- **Selected Mode:** `sequential`
- **Scores:** Ambiguity `1` | Parallelism `1` | Horizon `1` | Rigor `2` | Oversight `2`
- **Rationale:** Small, single-issue change with tightly coupled cross-file wording and offline pytest guards; sequential TDD execution avoids coordination overhead.
- **Escalation / Fallback:** Stay in `sequential`; no fan-out needed.

## Phase 1: Offline Test Guards (TDD Red)
- [ ] Task: Add failing tests in `skills/conductor-setup/tests/test_skill_text.py` for `rules/conductor_goldfish_spec_review.md`, `linear-issues`, `github-issues`, `conductor-new-track`, `goldfish-review`, and `README.md`
- [ ] Task: Add failing tests in `skills/conductor-setup/tests/test_workflow_template.py` for `## Spec Review (goldfish pass)` placement and clauses
- [ ] Task: Run pytest and confirm Red phase failures

## Phase 2: Plugin Product Changes (TDD Green)
- [ ] Task: Create `rules/conductor_goldfish_spec_review.md` with always-on frontmatter and `1..20`-line body
- [ ] Task: Update `skills/linear-issues/SKILL.md` and `skills/github-issues/SKILL.md` (`### Spec review` gate, §6, §7)
- [ ] Task: Update `skills/conductor-new-track/SKILL.md` (§2.2, §2.2-L, §2.2-G Create and Link)
- [ ] Task: Update `skills/goldfish-review/SKILL.md` (frontmatter, Role table, When to run, §1–§4, §6, Wiring)
- [ ] Task: Insert `## Spec Review (goldfish pass)` into `skills/conductor-setup/assets/workflow.md` and add `## 🐟 Goldfish spec review` to `README.md`
- [ ] Task: Run full pytest suite to verify Green phase and commit plugin product changes `(CON-33)`

## Phase 3: Fork-Local Updates & Verification
- [ ] Task: Update `conductor/workflow.md` (verbatim match with `assets/workflow.md`), `conductor/FORK.md`, and `conductor/upstream-split-plan.md` in a separate `chore(conductor)` commit
- [ ] Task: Run Phase Verification & Checkpoint (Refer to `conductor/workflow.md`)
