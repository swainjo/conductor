# Linear workspace

Skills in `linear-issues`, `linear-review`, `linear-handoff`, and
`linear-label-review` read this file for team identity and label taxonomy.
Change it here, not in each skill. When this file exists, park Linear-linked
work with **linear-handoff**; file-only tracks use **conductor-handoff**.

Linear-first is **on** when this file exists. Do not commit API keys.

| Field | Value |
|-------|-------|
| **Workspace** | `happy-stay-days` |
| **Team name** | `Conductor` |
| **Team id** | `0287dc16-bbff-4d18-96dd-b5587fcdff9b` |
| **Issue prefix** | `CON-` |
| **Issue URL** | `https://linear.app/happy-stay-days/issue/CON-XXX/…` |
| **Done policy** | `on-merge` |

**Fallback:** `LINEAR_API_KEY` (Linear → Settings → API → Personal API keys)
powers `scripts/linear_cli.py` when the Linear MCP is unavailable. Its
`transition` command moves an issue and posts the comment in one step (dry run
unless `--execute`); `scripts/conductor_reconcile.py` is a read-only drift
report.
`LINEAR_TEAM_NAME` (or `--team`) is required by `scripts/linear_create_issue.py`.

## Done policy

| Value | Meaning |
|-------|---------|
| `explicit` | Default. Done needs an explicit user instruction in the current session. |
| `on-merge` | A merged PR authorises Done when (a) it references the issue, and (b) `gh pr view <n> --json state,mergedAt,baseRefName` shows `state` = `MERGED` and `baseRefName` equal to the default branch from `gh repo view --json defaultBranchRef`. |

A tracker file with no `Done policy` row is read as `explicit`.

## Canonical states

`triage`, `backlog`, `in-progress`, `in-review`, `blocked`, `done`, `obsolete`
map to the Linear workflow states Triage, Backlog, In Progress, In Review,
Blocked, Done and Canceled. If the team has no Blocked workflow state,
`blocked` is carried by a `Blocked` label.

```
python3 scripts/linear_cli.py transition <ISSUE> --state <state> \
  [--comment-file PATH | --comment TEXT] [--pr URL_OR_SHA] \
  [--allow-backward] [--execute]
```

Without `--execute` it prints the JSON plan and writes nothing. `--state done`
requires `--pr`.

## Label taxonomy

Every issue should carry **2–4 labels** from orthogonal groups.
`linear-label-review` reads this section.

### Class (required — pick 1)

| Label | Use when |
|-------|----------|
| Feature | New capability |
| Bug | Defect / regression |
| Improvement | Enhancement of existing behavior |
| Chore | Tooling, refactor, maintenance |
| Spec | Planning / specification-only |

### Surface (required — pick 1)

Map the **dominant changed path** to a Surface label.

| Surface label | Repo path |
|---------------|-----------|
| SDD skills | `skills/conductor-*/` |
| Linear skills | `skills/linear-*/` |
| GitHub skills | `skills/github-*/` |
| Rules | `rules/` |
| Plugin packaging | `plugin.json`, `.claude-plugin/` |

### Domain (optional — pick 0–1)

| Domain label | Use when |
|--------------|----------|
| *(none yet)* | Add product-area labels here if the team uses them |

### Platform (optional — pick 0–1)

| Platform label | Use when |
|----------------|----------|
| CI & Dev Environment | CI, scripts, dependency files, Conductor/Linear automation |
| MCP / Claude Code | MCP registration, Claude/Cursor connectors |
| Security | Auth, secrets, path handling |

### Quality (optional — pick 0–1)

| Quality label | Use when it is the **primary** goal |
|---------------|--------------------------------------|
| Performance | Speed / resource use |
| Usability | Human interaction quality |
| AI Output Quality | Agent/LLM output quality |
| Code Quality | Structure, tests, maintainability |
