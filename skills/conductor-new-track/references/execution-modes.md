# Execution Modes & Harness Capability Reference

> **Strictly On-Demand Reference:** Load this file **only on-demand** during `conductor-new-track` §2.3 execution-mode planning or dispatch/template lookup. **Never** add this file to default skill context loads (`conductor-implement`, `conductor-new-track` §1.2/§2.1, `conductor-review`, `conductor-status`, or `goldfish-review`).

This reference maps the canonical execution modes defined in `skills/conductor-setup/assets/workflow.md` (`## Execution Mode Selection`) onto Antigravity and other supported harnesses, provides a reusable pre-flight triage template, and supplies copy-pasteable `plan.md` examples for each mode.

---

## 1. Harness Capability Mapping & Graceful Fallbacks

Canonical modes stored in `plan.md` under `## Execution Mode` -> `Selected Mode` are:
- `sequential`
- `swarm`
- `epic-governor`
- `teamwork`
- `teamwork [skip-interview]`

When reading `plan.md`, `conductor-implement` normalizes common aliases (`Orchestrator` -> `sequential`, `/swarm` -> `swarm`, `/teamwork` and `/teamwork [skip-interview]` -> `teamwork`) and pauses with a single-choice confirmation before running any non-sequential or unrecognized mode sequentially.

### Capability Matrix

| Canonical Mode | Antigravity | Claude Code | Cursor | Gemini CLI |
| :--- | :--- | :--- | :--- | :--- |
| **`sequential`** | **Orchestrator** (model selector + `conductor-implement`) | Sequential `conductor-implement` in main session | Sequential `conductor-implement` in main Agent/Composer thread | Sequential `conductor-implement` in main CLI session |
| **`swarm`** | **`/swarm`** (disjoint worker board + verifier ratio + channel/landing plan) | Task/Agent subagents with isolated git worktrees (or fallback to `sequential`) | Background Agents / parallel worktrees (or fallback to `sequential`) | Extension subagents with disjoint file scopes (or fallback to `sequential`) |
| **`epic-governor`** | **`epic-governor`** skill (wave-ordered sub-issue orchestration; requires parent epic track in `conductor/tracks/*/metadata.json`) | Parent-epic coordinator using Task/Agent subagents per wave (or fallback to `sequential` per sub-issue track) | Sequential/worktree execution per sub-issue track under the parent epic `plan.md` | Extension subagent per wave or `sequential` per sub-issue track |
| **`teamwork`** | **`/teamwork`** (scoping interview + multi-milestone roles & audit gates) | Multi-phase Task/Agent subagent workflow (spec -> implement -> review) or `sequential` phases | Multi-step Composer planning + implementation + review phases | Multi-turn CLI planning + subagent or `sequential` milestone execution |
| **`teamwork [skip-interview]`** | **`/teamwork [skip-interview]`** (only when Stages 1–2 locked an unambiguous spec & AC) | Direct multi-milestone subagent dispatch from locked spec/AC (or `sequential` phases) | Direct phased execution from locked `plan.md` + `spec.md`/issue AC | Direct phased execution from locked `plan.md` + `spec.md`/issue AC |

### User-Invoked Slash Command Rule

- **`/swarm` and `/teamwork` are user-invoked slash commands.** Neither `conductor-new-track` nor `conductor-implement` may silently auto-invoke `/swarm` or `/teamwork`.
- When `Selected Mode` is `swarm`, `epic-governor`, or `teamwork` (including `teamwork [skip-interview]`), `conductor-new-track` §2.5 step 8 (and `conductor-implement` §3.3 when proceeding with the planned mode) outputs the exact ready-to-paste command or handoff prompt referencing `plan.md` and the linked tracker issue (or `spec.md`), reminds the user of the required review gate, and includes the **Finishing a Track** close-out checklist.

### Graceful Fallback Rules (Hosts Lacking Multi-Agent Commands)

When the active harness lacks `/swarm`, `/teamwork`, or `epic-governor`:

1. **Preserve the Plan Structure & Checkboxes:** Keep the `## Execution Mode` metadata block and all `- [ ]` task checkboxes in `plan.md` intact so `conductor-status` and `conductor_reconcile.py` continue to track completion accurately.
2. **Fallback for `swarm`:**
   - If the host supports subagents + git worktrees (e.g., Claude Code Task/Agent subagents, Cursor worktrees, Gemini CLI subagents), lock the `Shared Contract` first, launch one subagent per disjoint slice enforcing `Owned Files / Scope` and `Must Not Touch`, run an independent verifier check over diffs/tests, and land changes sequentially to the target branch.
   - If the host does not support parallel subagents/worktrees, ask the user via single-choice confirmation to override `plan.md` to `sequential` (recording `Override: sequential` under `## Execution Mode`) and execute each slice phase-by-phase using `conductor-implement`.
3. **Fallback for `epic-governor`:**
   - First verify the parent epic track exists in `conductor/tracks/*/metadata.json`.
   - Execute each wave's sub-issues (`(PREFIX-YYY)` / `(#N)`) sequentially via `conductor-implement` or host-native subagents in wave order, running an integration/seam check between waves.
4. **Fallback for `teamwork` / `teamwork [skip-interview]`:**
   - If the spec has open ambiguities (default `teamwork`), finish scoping questions in the current session before coding; never execute a `[skip-interview]` plan without locked acceptance criteria.
   - Execute each milestone phase-by-phase (`sequential` or host subagents), treating each milestone's acceptance gate as a hard verification checkpoint before starting the next milestone.
5. **Universal Close-Out Invariant (No Bypass):** Regardless of host or fallback path, every track must finish with `### Finishing a Track`:
   - All `plan.md` checkboxes ticked (`[x]`)
   - Quality gates passing (tests, coverage, lint/types, and project changelog entry where applicable)
   - Final review gate run (`conductor-review`, `linear-review`, or `github-review`)
   - Linked issue / `tracks.md` status updated per `Done policy` (`explicit` vs `on-merge`)
   - Track directory archived to `conductor/archive/<track_id>/` (when `Done policy` permits closing in tracker-backed mode, or in file-based mode) and `conductor/product.md` checked/updated if capabilities changed or an epic closed.

---

## 2. Pre-Flight Triage Template (Copy-Pasteable)

Use this template during `conductor-new-track` §2.3 (or before scaling any non-trivial task) to classify write-set coupling, score the 5-axis rubric (`workflow.md` `## Execution Mode Selection`), and populate `## Execution Mode` in `plan.md`:

```markdown
# Task Pre-Flight Triage: <Title>

## 1. Outcome & Verification
- **Goal:** <Concrete artifact, behavior, or state when finished>
- **Done Gate:** <Exact test, lint, build, or benchmark commands proving completion>
- **Non-Goals:** <Explicitly out of scope>

## 2. Unknowns & Constraints
- **Open Decisions:** <Unresolved product/architecture questions, or "None">
- **Constraints:** <Compatibility, security, deadlines, quota budget>

## 3. Decomposition & Coupling
- **Work Units:**
  1. <Unit A> — touches: `<paths>`
  2. <Unit B> — touches: `<paths>`
  3. <Unit C> — touches: `<paths>`
- **Coupling Class:** `Disjoint` | `Interface-Coupled` | `Tightly Coupled`
- **Shared Contract:** <Frozen interfaces/schemas/invariants workers must obey, or "N/A">

## 4. Mode Decision (workflow.md 5-Axis Rubric, 1–3 Scale)
- **Scores:** Ambiguity `_` | Parallelism `_` | Horizon `_` | Rigor `_` | Oversight `_`
- **Selected Mode:** `sequential` | `swarm` | `epic-governor` | `teamwork` | `teamwork [skip-interview]`
- **Rationale:** <1–2 sentences explaining why this mode fits and why alternatives do not>
- **Escalation / Fallback:** <Mid-flight re-routing trigger/action or host fallback, e.g. "`swarm -> sequential` if hot-file contention emerges; fallback to sequential `conductor-implement` if `/swarm` unavailable">
```

---

## 3. Concrete `plan.md` Examples by Mode

Every example below preserves `- [ ]` task checkboxes (`_OPEN_TASK_RE = r"^\s*- \[( |~)\]"`) for `conductor-status` and `conductor_reconcile.py`, includes the `## Execution Mode` metadata block, and closes with **Finishing a Track**.

### 3.1 `sequential` Example

```markdown
**Linear:** [CON-42](https://linear.app/example/issue/CON-42)

# Plan: Fix OAuth Token Refresh Race Condition

## Execution Mode

- **Selected Mode:** `sequential`
- **Coupling Class:** `Tightly Coupled`
- **Scores:** Ambiguity `1` | Parallelism `1` | Horizon `1` | Rigor `1` | Oversight `1`
- **Rationale:** Single-module fix touching one shared auth client file and its test suite; parallel authors would collide on the same lock/refresh loop.
- **Shared Contract:** `AuthClient.getToken()` must deduplicate concurrent refresh calls and preserve existing error types.
- **Escalation / Fallback:** `sequential -> swarm` only if investigation uncovers >= 3 unrelated modules; default `conductor-implement` on all hosts.

## Phase 1: Reproduction & Fix

- [ ] Task: Write failing concurrency test reproducing duplicate refresh calls in `tests/auth_client.test.ts`
- [ ] Task: Implement single-flight promise deduplication in `src/auth/client.ts`
- [ ] Task: Run test suite and verify >80% coverage for `src/auth/client.ts`
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Close-out

- [ ] Task: Run review gate (`conductor-review` / `linear-review` / `github-review`) and resolve any findings
- [ ] Task: Run **Finishing a Track** checks (all boxes `[x]`, quality gates & changelog entry check, update issue status per `Done policy`, archive to `conductor/archive/<track_id>/` when `Done policy` permits, check `conductor/product.md`)
```

### 3.2 `swarm` Example

```markdown
**GitHub:** [owner/repo#108](https://github.com/owner/repo/issues/108)

# Plan: Add Export Formatters (CSV, Parquet, JSONL)

## Execution Mode

- **Selected Mode:** `swarm`
- **Coupling Class:** `Interface-Coupled` (shared `Exporter` interface frozen in Phase 1; formatter modules `Disjoint` in Phase 2)
- **Scores:** Ambiguity `1` | Parallelism `2` | Horizon `2` | Rigor `2` | Oversight `2`
- **Rationale:** Requirements and `Exporter` contract are clear, yielding 3 disjoint formatter + test slices plus an independent verifier.
- **Shared Contract:** All formatters implement `Exporter.write(rows, stream)` in `src/export/types.ts` (frozen before fan-out); no worker modifies `src/export/types.ts` or `src/export/registry.ts` during Phase 2.
- **Escalation / Fallback:** `swarm -> sequential` if shared streaming helpers require simultaneous edits to `src/export/types.ts`; host fallback uses subagents/worktrees per slice or single-choice override to `sequential`.

## Shared Contract & Worker Roster

- **Verifier Ratio:** 1 independent `verifier` for 3 authors (`1:3`).
- **Channel Plan:** Single coordination channel (4 workers total across 1 area; split into separate area channels only if >8 workers or >=2 independent areas).
- **Integration / Landing Plan:** Authors commit on isolated `share` workspaces, post `[done]` with test output; `verifier` audits diffs against `Exporter` contract and runs full suite before sequential fast-forward/merge onto the active branch.

| Worker Name | Owned Files / Scope | Must Not Touch | Workspace Mode | Done Condition |
| :--- | :--- | :--- | :--- | :--- |
| `csv-author` | `src/export/csv.ts`, `tests/export/csv.test.ts` | `src/export/types.ts`, `parquet.*`, `jsonl.*` | `share` | CSV unit tests pass, `[done]` posted |
| `parquet-author` | `src/export/parquet.ts`, `tests/export/parquet.test.ts` | `src/export/types.ts`, `csv.*`, `jsonl.*` | `share` | Parquet unit tests pass, `[done]` posted |
| `jsonl-author` | `src/export/jsonl.ts`, `tests/export/jsonl.test.ts` | `src/export/types.ts`, `csv.*`, `parquet.*` | `share` | JSONL unit tests pass, `[done]` posted |
| `verifier` | Read-only diff audit + integration test run | All source files (`src/**`, `tests/**`) | `inherit` | Contract compliance & full test suite verified |

## Phase 1: Contract Lock (`sequential` pre-fan-out)

- [ ] Task: Freeze `Exporter` interface and error contract in `src/export/types.ts`
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Phase 2: Parallel Formatter Slices (`swarm`)

- [ ] Task: (`csv-author`) Write failing tests and implement `src/export/csv.ts`
- [ ] Task: (`parquet-author`) Write failing tests and implement `src/export/parquet.ts`
- [ ] Task: (`jsonl-author`) Write failing tests and implement `src/export/jsonl.ts`
- [ ] Task: (`verifier`) Audit worker diffs, verify contract invariants, and run full test suite
- [ ] Task: Register all three formatters in `src/export/registry.ts` and verify end-to-end export integration tests
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Close-out

- [ ] Task: Run review gate (`conductor-review` / `linear-review` / `github-review`) and resolve any findings
- [ ] Task: Run **Finishing a Track** checks (all boxes `[x]`, quality gates & changelog entry check, update issue status per `Done policy`, archive to `conductor/archive/<track_id>/` when `Done policy` permits, check `conductor/product.md`)
```

### 3.3 `epic-governor` Example

> **Prerequisite:** Before handing off to `epic-governor`, confirm the parent epic track exists at `conductor/tracks/<epic_track_dir>/metadata.json` pointing to the parent epic (`"linear": "PREFIX-100"` or `"github": "owner/repo#100"`).

```markdown
**Linear:** [CON-100](https://linear.app/example/issue/CON-100)

# Plan: Billing Webhook Pipeline v2 (Epic Track)

## Execution Mode

- **Selected Mode:** `epic-governor`
- **Coupling Class:** `Interface-Coupled` across waves (`CON-101` freezes schema before `CON-102`/`CON-103` parallel wave)
- **Scores:** Ambiguity `2` | Parallelism `3` | Horizon `3` | Rigor `3` | Oversight `2`
- **Rationale:** Parent epic spans 4 tracked sub-issues with wave dependencies and cross-issue seam verification.
- **Shared Contract:** `WebhookEvent` v2 schema frozen in `CON-101` before Wave 2 sub-issues start; each sub-issue owns disjoint modules.
- **Escalation / Fallback:** On hosts without `epic-governor`, execute sub-issue tracks sequentially per wave via `conductor-implement` and run an explicit seam check after each wave.

## Wave 1: Schema & Signature Verification (CON-101)

- [ ] Task: Define `WebhookEvent` v2 schema and signature verification contract (CON-101)
- [ ] Task: Verify contract tests and publish schema fixtures for Wave 2 (CON-101)
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Wave 2: Event Processors — Parallel Disjoint Sub-Issues (CON-102, CON-103)

- [ ] Task: Implement invoice event processor and idempotency tests (CON-102)
- [ ] Task: Implement refund event processor and retry backoff tests (CON-103)
- [ ] Task: Run cross-wave integration / seam check across `CON-101`..`CON-103`
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Wave 3: Observability & Docs (CON-104)

- [ ] Task: Add webhook lag metrics, dashboard alerts, and `README.md` migration notes (CON-104)
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Close-out

- [ ] Task: Run review gate (`linear-review` / `github-review` / `conductor-review`) across sub-issues and epic seams
- [ ] Task: Run **Finishing a Track** checks (all boxes `[x]`, quality gates & changelog entry check, update **CON-100** status per `Done policy`, archive to `conductor/archive/<track_id>/` when `Done policy` permits, update `conductor/product.md` for new billing capabilities)
```

### 3.4 `teamwork [skip-interview]` Example

> **`[skip-interview]` Rule:** Use `teamwork [skip-interview]` **only** when Stages 1–2 (or prior signed-off specification) already produced unambiguous requirements and objective acceptance criteria. If open design or product questions remain, use `teamwork` (default interview) instead.

```markdown
# Plan: Multi-Tenant Row-Level Isolation Migration

## Execution Mode

- **Selected Mode:** `teamwork [skip-interview]`
- **Coupling Class:** `Interface-Coupled`
- **Scores:** Ambiguity `1` | Parallelism `3` | Horizon `3` | Rigor `3` | Oversight `3`
- **Rationale:** Long-horizon cross-cutting migration requiring formal milestone audit gates; `spec.md` is already signed off with locked acceptance criteria, so `[skip-interview]` is safe.
- **Shared Contract:** Every repository query must require `TenantContext`; zero cross-tenant reads permitted under integration test suite.
- **Escalation / Fallback:** `teamwork -> swarm` once Milestone 1 locks tenant context middleware if remaining table migrations are disjoint; fallback on hosts without `/teamwork` runs each milestone sequentially via `conductor-implement` with mandatory gate verification between milestones.

## Interview Directive & Explicit Non-Goals

- **Interview Directive:** `[skip-interview]` — `spec.md` (approved 2026-12-09) locks all acceptance criteria and schema constraints. (If new ambiguity emerges during Milestone 1, pause and switch to interactive clarification before continuing.)
- **Explicit Non-Goals:**
  - No billing tier changes or per-tenant rate-limit tuning in this track.
  - No UI theme or admin dashboard redesign.

## Milestone 1: Tenant Context Middleware & Audit Gate

- [ ] Task: Write failing auth-context propagation and missing-tenant rejection tests
- [ ] Task: Implement `TenantContext` middleware and request scoping
- [ ] Task: **Milestone 1 Acceptance Gate:** `pytest tests/middleware/` passes with 0 cross-tenant leaks and >85% coverage
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Milestone 2: Data Access Layer & RLS Policies

- [ ] Task: Write failing cross-tenant isolation tests for `orders`, `invoices`, and `audit_logs`
- [ ] Task: Add PostgreSQL RLS policies and update repository queries to require `TenantContext`
- [ ] Task: **Milestone 2 Acceptance Gate:** Migration up/down + RLS isolation suite pass cleanly on staging fixture DB
- [ ] Task: Phase Verification & Checkpoint (Refer to workflow.md)

## Close-out

- [ ] Task: Run final review gate (`conductor-review` / `linear-review` / `github-review`) and adversarial security checks
- [ ] Task: Run **Finishing a Track** checks (all boxes `[x]`, quality gates & changelog entry check, update `conductor/tracks.md` or issue status per `Done policy`, archive to `conductor/archive/<track_id>/` when `Done policy` permits, check `conductor/product.md`)
```
