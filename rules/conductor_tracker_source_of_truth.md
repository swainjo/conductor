---
trigger: always_on
alwaysApply: true
description: Conductor projects with a tracker file (conductor/linear.md or conductor/github.md) take lifecycle status from the issue tracker, never from plan.md or tracks.md.
---

# Conductor: tracker is the source of truth for status

Applies only if `conductor/linear.md` or `conductor/github.md` exists. If neither exists, ignore this rule.

- That tracker is the only source of truth for **lifecycle status** (backlog, in progress, in review, done).
- `plan.md` markers and `tracks.md` are not. Other `conductor/` files stay the source of truth for product context.
- Before answering "what's next", "what's in progress" or "status", or before starting non-trivial work, read the open issues from the tracker:
  1. the tracker MCP, if available;
  2. else `python3 scripts/conductor_reconcile.py --workspace .`, which lists open issues by state;
  3. else ask the human.
- Do not answer from memory or from `plan.md` alone.
- For how to read and update issues, use the `linear-issues` or `github-issues` skill.
