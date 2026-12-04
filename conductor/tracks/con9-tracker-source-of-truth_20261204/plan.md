**Linear:** [CON-9](https://linear.app/happy-stay-days/issue/CON-9/tracker-source-of-truth-hardening-always-on-rule-one-shot-transition)

# Plan: Tracker source-of-truth hardening

The CON-9 description is the spec (FR-1..FR-5, AC-1..AC-12). Test command:
`uv run --with pytest --with pytest-cov pytest skills/conductor-setup/tests/ skills/conductor-setup/assets/github/tests/ skills/conductor-setup/assets/linear/tests/ --cov=skills/conductor-setup --cov-report=term`

Commit rule (AC-12): a commit touching `conductor/` or root `scripts/` touches
no other path.

## Phase 1: Always-on rule and installer (FR-1)

- [ ] Task: Write failing tests `skills/conductor-setup/tests/test_tracker_rule.py`
  - [ ] Rule file has `trigger: always_on`; body ≤ 20 lines (AC-1)
  - [ ] No instruction file → creates `AGENTS.md` with one marker block; second run leaves identical content (AC-2)
  - [ ] Existing `CLAUDE.md` + `GEMINI.md` → block in both, prior content kept, no `AGENTS.md` (AC-2)
  - [ ] Start marker without end marker → exit 1
- [ ] Task: Add `rules/conductor_tracker_source_of_truth.md`
- [ ] Task: Implement `skills/conductor-setup/scripts/tracker_rule.py` (`install --workspace DIR [--rule-file PATH]`)
- [ ] Task: `conductor-setup` SKILL.md: Yes/No rule-install step in both Linear and GitHub Enable branches
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase 2: Done policy field (FR-2)

- [ ] Task: Write failing template tests: new `assets/linear/tests/test_linear_template.py`, extend `assets/github/tests/test_github_template.py` (`Done policy` row = `explicit`) (AC-3)
- [ ] Task: Add `Done policy` row to both tracker templates; Linear "Fallback" paragraph names `transition` and `conductor_reconcile.py`; `github.md` Done row and `Closes #N` paragraph gain the on-merge text
- [ ] Task: `linear-issues` and `github-issues` "Hard rules (status changes)": existing bullets verbatim under the `explicit` lead-in, new `on-merge` paragraph; other "only on explicit user instruction" lines gain "(or per `Done policy`)" (AC-3)
- [ ] Task: Both `reference.md` files: append the on-merge exception to Done / close-task notes
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase 3: Linear `transition` (FR-3)

- [ ] Task: Resolve CON-9 open point with the user: Linear team has no `Blocked` workflow state (label only). Refuse per check 6, or fall back to the label? Update CON-9 with the answer before coding `blocked`
- [ ] Task: Write failing tests in `assets/linear/tests/test_linear_cli.py`
  - [ ] Dry-run prints plan, zero mutations (AC-4)
  - [ ] `--execute --comment-file` with quote + backtick: one state mutation then one comment mutation, body byte-identical (AC-5)
  - [ ] `done` without `--pr`; `Merged:` append; same-state no-op; backward with/without `--allow-backward`; `blocked` → `in-progress`; `--pr` with non-done; exit 2 without key (AC-6)
  - [ ] State type `completed` / `canceled` → `done` / `obsolete`; unmapped name → `from: null`; missing target state → check 6
  - [ ] Argument errors exit 1 (not argparse's 2)
- [ ] Task: Implement `transition` in `assets/linear/scripts/linear_cli.py`; existing subcommands unchanged
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase 4: GitHub `transition` (FR-3)

- [ ] Task: Write failing tests `assets/github/tests/test_github_cli.py` (`subprocess` mocked)
  - [ ] AC-6 cases for the GitHub CLI
  - [ ] `in-review` on issue labelled `in-progress`: one `gh issue edit --add-label in-review --remove-label in-progress` (AC-7)
  - [ ] `obsolete`: `edit --remove-label` then `close --reason "not planned"`; closed → other closed state is a single `close` (AC-7)
  - [ ] Target label not in `gh label list --limit 1000` → exit 1, no writes (AC-7)
  - [ ] Current-state derivation (closed reasons, label precedence, `triage` → `backlog`); `owner/repo#N` adds `--repo`
- [ ] Task: Implement `assets/github/scripts/github_cli.py`
- [ ] Task: `conductor-setup` SKILL.md: GitHub-first copies `github_cli.py`
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase 5: Reconcile (FR-4)

- [ ] Task: Write failing tests `skills/conductor-setup/tests/test_conductor_reconcile.py` with fixture workspaces, AC-8 (a)–(l), plus the read-only assertion (no mutation; only `pr list`, `issue list`, `issue view`)
- [ ] Task: Implement `assets/scripts/conductor_reconcile.py`
  - [ ] Backend + `Done policy` parsing; both / neither tracker file
  - [ ] Open issues (Linear GraphQL, GitHub `gh`), merged PRs, tracks, per-track issue lookup
  - [ ] Issue-reference matching (title/body id, branch segment); init-PR and close-out-task rules; sub-issue heading annotations
  - [ ] State lists and the six drift keys
- [ ] Task: `conductor-setup` SKILL.md: both backends copy `conductor_reconcile.py`
- [ ] Task: `conductor-status` SKILL.md: additive Drift step (AC-9)
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase 6: Standing authorisation, close-out line, docs (FR-5)

- [ ] Task: `linear-issues` and `github-issues`: "Standing authorisation" section; mention `transition` in §1, §3, §4 (AC-10)
- [ ] Task: Both `reference.md` files: "Close-out line (no tracker access)" subsection (AC-10)
- [ ] Task: `README.md`: list the rule and the new commands
- [ ] Task: Run the coverage command; each new/changed script ≥ 80% (AC-11)
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase 7: Fork-only wiring and close-out

- [ ] Task: `chore(conductor)`: copy `linear_cli.py` and `conductor_reconcile.py` byte-identical to root `scripts/`; set `conductor/linear.md` `Done policy` = `on-merge`; update `conductor/tech-stack.md`, `conductor/FORK.md` (path list + grep), `conductor/upstream-split-plan.md` (AC-12)
- [ ] Task: Verify AC-12: `cmp` on both script pairs; `git log --name-only main..HEAD` shows no mixed commit
- [ ] Task: Run **linear-review** against CON-9 acceptance criteria; tick ACs on the issue
- [ ] Task: Push branch; post CON-9 finish comment; set CON-9 In Review
- [ ] Task: Mark **CON-9** Done in Linear per `Done policy`
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)
