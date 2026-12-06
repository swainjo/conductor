#!/usr/bin/env python3
"""Deterministic non-MCP Linear transport for hooks, CI, and headless sessions.

The Linear MCP (Cursor Linear plugin / claude.ai Linear connector) is the primary
path for interactive agent sessions. This CLI is the deterministic fallback: plain
GraphQL over LINEAR_API_KEY, no OAuth, no browser. Skills follow
**Linear MCP -> linear_cli.py -> ask the user**.

Requires LINEAR_API_KEY (Linear -> Settings -> API -> Personal API keys). See
conductor/linear.md in the consuming project for team identity.

Verbs:
  get-issue ABC-12              # JSON: identifier, title, description, state, labels, parent, url
  list-sub-issues ABC-12        # JSON list: identifier, title, state
  set-state ABC-12 "In Progress"
  comment ABC-12 "body markdown"
  transition ABC-12 --state in-review [--comment-file F | --comment TEXT]
             [--pr URL_OR_SHA] [--allow-backward] [--execute]
      # one-shot state change (+ label + comment). Dry-run by default: prints
      # a JSON plan, writes only with --execute. Canonical states: triage,
      # backlog, in-progress, in-review, blocked, done, obsolete.

Exit codes (fail-open friendly for hook callers):
  0  success
  2  LINEAR_API_KEY not set (degraded — caller should fall back, not treat as error)
  1  hard failure after retries (network/API/validation); for `transition` also
     argument errors and refused transitions (no argparse exit 2 there)

Usage:
  LINEAR_API_KEY=lin_api_... python scripts/linear_cli.py get-issue ABC-12
  LINEAR_API_KEY=lin_api_... python scripts/linear_cli.py set-state ABC-12 "In Progress"
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request

GRAPHQL_URL = "https://api.linear.app/graphql"

# Bounded retry on transient transport errors.
_MAX_ATTEMPTS = 4
_BACKOFF_SECONDS = (2, 4, 8)

EXIT_OK = 0
EXIT_HARD_FAILURE = 1
EXIT_NO_KEY = 2


class LinearCliError(RuntimeError):
    """A hard failure that should surface as EXIT_HARD_FAILURE."""


def _sleep(seconds: float) -> None:  # indirection kept simple for test monkeypatching
    time.sleep(seconds)


def graphql(api_key: str, query: str, variables: dict | None = None) -> dict:
    """POST a GraphQL request, retrying transient transport errors with backoff.

    HTTP 429 and 5xx and URLError (network) are retried; GraphQL-level `errors`
    and 4xx (other than 429) fail immediately — retrying would not help.
    """
    payload = json.dumps({"query": query, "variables": variables or {}}).encode()
    last_exc: Exception | None = None
    for attempt in range(_MAX_ATTEMPTS):
        req = urllib.request.Request(
            GRAPHQL_URL,
            data=payload,
            headers={"Authorization": api_key, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode())
            if body.get("errors"):
                raise LinearCliError(json.dumps(body["errors"], indent=2))
            return body["data"]
        except urllib.error.HTTPError as exc:
            if exc.code != 429 and exc.code < 500:
                detail = exc.read().decode(errors="replace") if exc.fp else ""
                raise LinearCliError(f"HTTP {exc.code}: {detail}") from exc
            last_exc = exc
        except urllib.error.URLError as exc:
            last_exc = exc
        if attempt < _MAX_ATTEMPTS - 1:
            _sleep(_BACKOFF_SECONDS[attempt])
    raise LinearCliError(f"GraphQL request failed after {_MAX_ATTEMPTS} attempts: {last_exc}")


def _issue_by_identifier(api_key: str, identifier: str) -> dict:
    """Resolve PREFIX-XXX to its issue node (Linear `issue(id:)` accepts identifiers)."""
    query = """
    query Issue($id: String!) {
      issue(id: $id) {
        id
        identifier
        title
        description
        url
        state { id name type }
        labels { nodes { id name } }
        parent { identifier title }
        team { id }
      }
    }
    """
    data = graphql(api_key, query, {"id": identifier})
    issue = data.get("issue")
    if not issue:
        raise LinearCliError(f"Issue not found: {identifier}")
    return issue


def cmd_get_issue(api_key: str, identifier: str) -> dict:
    issue = _issue_by_identifier(api_key, identifier)
    return {
        "identifier": issue["identifier"],
        "title": issue["title"],
        "description": issue.get("description") or "",
        "state": (issue.get("state") or {}).get("name"),
        "state_type": (issue.get("state") or {}).get("type"),
        "labels": [n["name"] for n in (issue.get("labels") or {}).get("nodes", [])],
        "parent": (issue.get("parent") or {}).get("identifier"),
        "url": issue.get("url"),
    }


def cmd_list_sub_issues(api_key: str, identifier: str) -> list[dict]:
    query = """
    query SubIssues($id: String!) {
      issue(id: $id) {
        children { nodes { identifier title state { name } } }
      }
    }
    """
    data = graphql(api_key, query, {"id": identifier})
    issue = data.get("issue")
    if not issue:
        raise LinearCliError(f"Issue not found: {identifier}")
    return [
        {
            "identifier": n["identifier"],
            "title": n["title"],
            "state": (n.get("state") or {}).get("name"),
        }
        for n in (issue.get("children") or {}).get("nodes", [])
    ]


def _resolve_state_id(api_key: str, team_id: str, state_name: str) -> str:
    query = """
    query TeamStates($teamId: String!) {
      team(id: $teamId) { states { nodes { id name } } }
    }
    """
    data = graphql(api_key, query, {"teamId": team_id})
    nodes = (((data.get("team") or {}).get("states")) or {}).get("nodes", [])
    for node in nodes:
        if node["name"].strip().lower() == state_name.strip().lower():
            return node["id"]
    available = ", ".join(sorted(n["name"] for n in nodes))
    raise LinearCliError(f"State {state_name!r} not found for team. Available: {available}")


def cmd_set_state(api_key: str, identifier: str, state_name: str) -> dict:
    issue = _issue_by_identifier(api_key, identifier)
    state_id = _resolve_state_id(api_key, issue["team"]["id"], state_name)
    mutation = """
    mutation SetState($id: String!, $stateId: String!) {
      issueUpdate(id: $id, input: { stateId: $stateId }) {
        success
        issue { identifier state { name } }
      }
    }
    """
    data = graphql(api_key, mutation, {"id": issue["id"], "stateId": state_id})
    result = data["issueUpdate"]
    if not result["success"]:
        raise LinearCliError(f"Failed to set state on {identifier}")
    return {"identifier": identifier, "state": result["issue"]["state"]["name"]}


def cmd_comment(api_key: str, identifier: str, body: str) -> dict:
    issue = _issue_by_identifier(api_key, identifier)
    mutation = """
    mutation Comment($issueId: String!, $body: String!) {
      commentCreate(input: { issueId: $issueId, body: $body }) {
        success
        comment { id }
      }
    }
    """
    data = graphql(api_key, mutation, {"issueId": issue["id"], "body": body})
    result = data["commentCreate"]
    if not result["success"]:
        raise LinearCliError(f"Failed to comment on {identifier}")
    return {"identifier": identifier, "comment_id": result["comment"]["id"]}


# --- transition -------------------------------------------------------------

# Canonical state -> Linear workflow state name.
CANONICAL_TO_LINEAR = {
    "triage": "Triage",
    "backlog": "Backlog",
    "in-progress": "In Progress",
    "in-review": "In Review",
    "blocked": "Blocked",
    "done": "Done",
    "obsolete": "Canceled",
}
_LINEAR_TO_CANONICAL = {
    name.lower(): key for key, name in CANONICAL_TO_LINEAR.items()
}
_FORWARD_ORDER = ["triage", "backlog", "in-progress", "in-review", "done"]
_CLOSED = ("done", "obsolete")
_BLOCKED = "Blocked"


class _ArgError(Exception):
    """Argument error on `transition`; surfaces as exit 1, not argparse's 2."""


class _TransitionParser(argparse.ArgumentParser):
    """ArgumentParser whose usage errors raise instead of exiting with 2."""

    def error(self, message: str):  # type: ignore[override]
        """Raise instead of exiting.

        Args:
            message: The usage error text from argparse.

        Raises:
            _ArgError: Always.
        """
        raise _ArgError(message)


def _add_transition_args(parser: argparse.ArgumentParser) -> None:
    """Add the `transition` arguments to a parser.

    Args:
        parser: The parser (or subparser) to extend.
    """
    parser.add_argument("issue", help="Issue identifier, e.g. ABC-12")
    parser.add_argument(
        "--state", required=True, choices=list(CANONICAL_TO_LINEAR)
    )
    parser.add_argument("--comment", help="Comment text")
    parser.add_argument(
        "--comment-file", help="Read the comment from this UTF-8 file"
    )
    parser.add_argument(
        "--pr", help="PR URL or SHA (required with --state done)"
    )
    parser.add_argument("--allow-backward", action="store_true")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Apply the plan (default: dry-run)",
    )


def _is_backward(current: str | None, target: str) -> bool:
    """Tell whether a move goes against the lifecycle.

    Args:
        current: Canonical state the issue is in, or None if unknown.
        target: Canonical state requested.

    Returns:
        True when the move is backward (see the spec's FR-3 check 5).
    """
    if current is None:
        return False
    if current in _CLOSED:
        return True
    if current in _FORWARD_ORDER and target in _FORWARD_ORDER:
        return _FORWARD_ORDER.index(target) < _FORWARD_ORDER.index(current)
    return False


def _team_states(api_key: str, team_id: str) -> list[dict]:
    """Fetch a team's workflow states.

    Args:
        api_key: Linear API key.
        team_id: Linear team id.

    Returns:
        State nodes with `id`, `name` and `type`.

    Raises:
        LinearCliError: If the GraphQL request fails.
    """
    query = """
    query TeamStates($teamId: String!) {
      team(id: $teamId) {
        states(first: 250) { nodes { id name type } }
      }
    }
    """
    team = graphql(api_key, query, {"teamId": team_id}).get("team") or {}
    return (team.get("states") or {}).get("nodes", [])


def _blocked_label(api_key: str, team_id: str) -> dict | None:
    """Find the `Blocked` label visible to a team.

    Looks at workspace labels and the team's own labels; a team label wins
    over a workspace label. Labels of other teams are ignored.

    Args:
        api_key: Linear API key.
        team_id: Linear team id of the issue.

    Returns:
        The label node (`id`, `name`), or None if there is none.

    Raises:
        LinearCliError: If the GraphQL request fails.
    """
    query = """
    query BlockedLabel($name: String!) {
      issueLabels(first: 250, filter: { name: { eqIgnoreCase: $name } }) {
        nodes { id name team { id } }
      }
    }
    """
    data = graphql(api_key, query, {"name": _BLOCKED})
    nodes = (data.get("issueLabels") or {}).get("nodes", [])
    team_scoped = [
        n for n in nodes if (n.get("team") or {}).get("id") == team_id
    ]
    workspace = [n for n in nodes if not n.get("team")]
    return (team_scoped or workspace or [None])[0]


def _find_named(nodes: list[dict], name: str) -> dict | None:
    """Find a node by name, ignoring case and surrounding whitespace.

    Args:
        nodes: Nodes with a `name` key.
        name: Name to look for.

    Returns:
        The first matching node, or None.
    """
    for node in nodes:
        if node["name"].strip().lower() == name.strip().lower():
            return node
    return None


def _validate_transition_args(args: argparse.Namespace) -> str | None:
    """Run check 1 (argument errors) and load the comment text.

    Args:
        args: Parsed `transition` arguments.

    Returns:
        The comment text from --comment or --comment-file, or None.

    Raises:
        _ArgError: On conflicting or invalid options, when the comment
            file cannot be read or is not valid UTF-8, or when the comment
            is empty or whitespace-only.
    """
    if args.comment is not None and args.comment_file is not None:
        raise _ArgError("--comment and --comment-file are mutually exclusive")
    if args.pr is not None and not args.pr.strip():
        raise _ArgError("--pr must not be empty")
    if args.pr is not None and args.state != "done":
        raise _ArgError("--pr is only valid with --state done")
    comment = args.comment
    if args.comment_file is not None:
        try:
            comment = pathlib.Path(args.comment_file).read_bytes().decode()
        except (OSError, UnicodeDecodeError) as exc:
            raise _ArgError(
                f"cannot read comment file {args.comment_file}: {exc}"
            ) from exc
    if comment is not None and not comment.strip():
        raise _ArgError("comment must not be empty or whitespace-only")
    return comment


def _step_failure(step: str, detail: str, state_applied: bool) -> str:
    """Build the stderr message for a failed write step.

    Args:
        step: Name of the step that failed.
        detail: Why it failed.
        state_applied: Whether the state change had already been applied.

    Returns:
        The message text.
    """
    applied = (
        "the state change was applied"
        if state_applied
        else "the state change was NOT applied"
    )
    return f"transition failed at step '{step}': {detail}; {applied}"


def cmd_transition(
    api_key: str, args: argparse.Namespace, comment: str | None
) -> tuple[dict, int]:
    """Plan a state transition and, with --execute, apply it.

    The plan JSON is printed once, before any write.

    Args:
        api_key: Linear API key.
        args: Parsed `transition` arguments.
        comment: Comment text from check 1, or None.

    Returns:
        A (plan, exit code) pair.

    Raises:
        LinearCliError: If a read fails, or a write fails (the message
            names the failed step and whether the state change applied).
    """
    target = args.state
    target_name = CANONICAL_TO_LINEAR[target]
    issue = _issue_by_identifier(api_key, args.issue)
    state = issue.get("state") or {}
    team_id = issue["team"]["id"]
    states = _team_states(api_key, team_id)
    issue_labels = (issue.get("labels") or {}).get("nodes", [])

    # Label mode: no Blocked workflow state, but a Blocked label is visible.
    label = None
    if _find_named(states, _BLOCKED) is None:
        label = _blocked_label(api_key, team_id)
    issue_label = _find_named(issue_labels, _BLOCKED)

    if state.get("type") == "completed":
        current: str | None = "done"
    elif state.get("type") == "canceled":
        current = "obsolete"
    elif label is not None and issue_label is not None:
        current = "blocked"
    else:
        current = _LINEAR_TO_CANONICAL.get(
            (state.get("name") or "").strip().lower()
        )

    plan: dict = {
        "issue": args.issue,
        "from": current,
        "to": target,
        "mapped_status": target_name,
        "labels_add": [],
        "labels_remove": [],
        "comment": None,
        "execute": bool(args.execute),
        "allowed": True,
        "reason": "",
    }
    if target == "blocked" and label is not None:
        plan["mapped_status"] = state.get("name")

    def stop(reason: str, allowed: bool, code: int) -> tuple[dict, int]:
        """Print the plan with a reason and return it with the exit code.

        Args:
            reason: Value for the plan's `reason`.
            allowed: Value for the plan's `allowed`.
            code: Exit code to return.

        Returns:
            The (plan, code) pair.
        """
        plan.update(allowed=allowed, reason=reason)
        print(json.dumps(plan, indent=2))
        return plan, code

    if current == target:
        return stop("already in state", True, EXIT_OK)
    if target == "done" and args.pr is None:
        return stop("done requires --pr", False, EXIT_HARD_FAILURE)
    if _is_backward(current, target) and not args.allow_backward:
        return stop("backward transition", False, EXIT_HARD_FAILURE)

    target_state = _find_named(states, target_name)
    need_state = False
    if target == "blocked" and label is not None:
        if current in ("done", "obsolete"):
            return stop(
                "cannot block a closed issue in label mode; "
                "move it to in-progress first",
                False,
                EXIT_HARD_FAILURE,
            )
        plan["labels_add"] = [label["name"]]
    elif target == "blocked" and target_state is None:
        return stop(
            "team has no Blocked workflow state and no Blocked label",
            False,
            EXIT_HARD_FAILURE,
        )
    elif target_state is None:
        return stop(
            f"team has no workflow state named {target_name!r}",
            False,
            EXIT_HARD_FAILURE,
        )
    else:
        need_state = (
            state.get("name") or ""
        ).strip().lower() != target_name.lower()
        if label is not None and issue_label is not None:
            plan["labels_remove"] = [issue_label["name"]]

    if args.state == "done":
        merged = f"Merged: {args.pr}"
        if comment is None:
            plan["comment"] = merged
        else:
            plan["comment"] = f"{comment}\n\n{merged}"
    else:
        plan["comment"] = comment
    print(json.dumps(plan, indent=2))
    if not args.execute:
        return plan, EXIT_OK

    state_applied = False

    def write(step: str, mutation: str, variables: dict, key: str) -> None:
        """Run one mutation and require `success`.

        Args:
            step: Step name for error messages.
            mutation: GraphQL mutation text.
            variables: Mutation variables.
            key: Payload field holding `success`.

        Raises:
            LinearCliError: If the request fails or success is false.
        """
        try:
            ok = graphql(api_key, mutation, variables)[key]["success"]
            detail = "API reported success=false"
        except (LinearCliError, KeyError, TypeError) as exc:
            ok, detail = False, str(exc)
        if not ok:
            raise LinearCliError(_step_failure(step, detail, state_applied))

    if need_state:
        write(
            "state change",
            "mutation SetState($id: String!, $stateId: String!) {"
            " issueUpdate(id: $id, input: { stateId: $stateId })"
            " { success } }",
            {"id": issue["id"], "stateId": target_state["id"]},
            "issueUpdate",
        )
        state_applied = True
    if plan["labels_add"]:
        write(
            "label change",
            "mutation AddLabel($id: String!, $labelId: String!) {"
            " issueAddLabel(id: $id, labelId: $labelId) { success } }",
            {"id": issue["id"], "labelId": label["id"]},
            "issueAddLabel",
        )
    if plan["labels_remove"]:
        write(
            "label change",
            "mutation RemoveLabel($id: String!, $labelId: String!) {"
            " issueRemoveLabel(id: $id, labelId: $labelId) { success } }",
            {"id": issue["id"], "labelId": issue_label["id"]},
            "issueRemoveLabel",
        )
    if plan["comment"] is not None:
        write(
            "comment",
            "mutation Comment($issueId: String!, $body: String!) {"
            " commentCreate(input: { issueId: $issueId, body: $body })"
            " { success } }",
            {"issueId": issue["id"], "body": plan["comment"]},
            "commentCreate",
        )
    return plan, EXIT_OK


def _main_transition(argv: list[str]) -> int:
    """Run `transition`; argument errors exit 1, missing credentials exit 2.

    Args:
        argv: Arguments after the `transition` verb.

    Returns:
        The process exit code.
    """
    parser = _TransitionParser(prog="linear_cli.py transition")
    _add_transition_args(parser)
    try:
        args = parser.parse_args(argv)
        comment = _validate_transition_args(args)
    except _ArgError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_HARD_FAILURE
    api_key = os.environ.get("LINEAR_API_KEY", "").strip()
    if not api_key:
        print(
            "LINEAR_API_KEY not set - cannot reach Linear. "
            "See conductor/linear.md.",
            file=sys.stderr,
        )
        return EXIT_NO_KEY
    try:
        return cmd_transition(api_key, args, comment)[1]
    except LinearCliError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_HARD_FAILURE


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="verb", required=True)

    p_get = sub.add_parser("get-issue", help="Fetch one issue as JSON")
    p_get.add_argument("identifier")

    p_sub = sub.add_parser("list-sub-issues", help="List an issue's children as JSON")
    p_sub.add_argument("identifier")

    p_state = sub.add_parser("set-state", help="Move an issue to a named workflow state")
    p_state.add_argument("identifier")
    p_state.add_argument("state")

    p_comment = sub.add_parser("comment", help="Post a markdown comment to an issue")
    p_comment.add_argument("identifier")
    p_comment.add_argument("body")

    p_tr = sub.add_parser(
        "transition", help="One-shot state change with optional comment"
    )
    _add_transition_args(p_tr)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point: dispatch `transition`, else the original verbs.

    Args:
        argv: Command-line arguments; defaults to `sys.argv[1:]`.

    Returns:
        The process exit code.
    """
    raw = sys.argv[1:] if argv is None else argv
    if raw and raw[0] == "transition":
        return _main_transition(raw[1:])
    args = build_parser().parse_args(argv)

    api_key = os.environ.get("LINEAR_API_KEY", "").strip()
    if not api_key:
        print(
            "LINEAR_API_KEY not set — cannot reach Linear via the CLI fallback.\n"
            "Set it (Linear -> Settings -> API -> Personal API keys) or use the Linear MCP.\n"
            "See conductor/linear.md.",
            file=sys.stderr,
        )
        return EXIT_NO_KEY

    try:
        if args.verb == "get-issue":
            result: object = cmd_get_issue(api_key, args.identifier)
        elif args.verb == "list-sub-issues":
            result = cmd_list_sub_issues(api_key, args.identifier)
        elif args.verb == "set-state":
            result = cmd_set_state(api_key, args.identifier, args.state)
        elif args.verb == "comment":
            result = cmd_comment(api_key, args.identifier, args.body)
        else:  # pragma: no cover - argparse enforces the choices
            raise LinearCliError(f"Unknown verb: {args.verb}")
    except LinearCliError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_HARD_FAILURE

    print(json.dumps(result, indent=2))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
