---
trigger: always_on
alwaysApply: true
description: Require a goldfish-review cold-read spec check before creating Linear or GitHub epics (parent issues) and work issues; Conductor tracks reuse that defined spec.
---

# Conductor: goldfish-review before creating Linear or GitHub issues

Applies whenever creating a Linear or GitHub epic (parent issue) or issue, with or without `conductor/` in the repo.

- Before creating any Linear or GitHub epic or issue (top-level or sub-issue; features, bugs, chores, refactors, specs/spikes; via MCP, CLI, or `conductor-new-track`), run the **goldfish-review** skill on the draft (or combined batch when creating an epic with sub-issues), triage findings, and get user Approve/Revise before creating the issue.
- **Excludes** handoff sub-issues (`linear-handoff` / `github-handoff`), which have their own optional handoff pass.
- **Opt-out:** skip only when the user explicitly says `"skip goldfish"` in the current turn (note once that it was skipped; never persisted across turns).
- **Conductor tracks use the defined spec:** in Linear-first and GitHub-first projects, the created issue is the spec; linking an existing complete issue does not require re-running `goldfish-review` unless it is too thin to implement and the user agrees to expand it.
