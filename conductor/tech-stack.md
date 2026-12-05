# Tech Stack

## Languages and formats

- Markdown for skills, rules, and SDD artifacts
- Python 3 (stdlib only) for setup resume checks, the tracker rule installer,
  the Linear GraphQL CLIs, the `gh`-wrapping GitHub CLI and the drift reconciler
- JSON for `plugin.json` and marketplace manifests

## Tooling

- Git + GitHub (`origin`: `swainjo/conductor`, `upstream`:
  `gemini-cli-extensions/conductor`)
- pytest run with `uv` for the Linear and GitHub CLIs, the reconciler, the rule
  installer, tracker templates and skill text (no network)
- Linear MCP when authenticated; `LINEAR_API_KEY` for CLI fallback
- Root `scripts/linear_cli.py` now has a one-shot `transition` command, and
  `scripts/conductor_reconcile.py` is a read-only drift report; both are
  byte-identical copies of the files under `skills/conductor-setup/assets/`
- `skills/conductor-setup/assets/github/scripts/github_cli.py` (`transition`
  through `gh`) ships as a setup asset for GitHub-first projects; this fork is
  Linear-first, so it has no root copy
- GitHub MCP when authenticated; `gh` as the CLI fallback (no bundled token)

## Hosts

- Cursor, Claude Code, Antigravity (plugin skills + UX adapters)

## Out of stack

No application server, database, or frontend framework. This repo is a plugin of
Markdown protocols plus small Python helpers.
