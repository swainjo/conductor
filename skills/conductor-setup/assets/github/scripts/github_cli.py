#!/usr/bin/env python3
"""One-shot GitHub issue lifecycle transition, a thin wrapper around `gh`.

Conductor represents the lifecycle state of a GitHub issue with the labels
`in-progress`, `in-review` and `blocked`, plus open/closed (and the close
reason). This CLI moves an issue to a canonical state in one command, prints
the plan as JSON, and (with --execute) applies it. It is a `gh` wrapper, not a
GraphQL client; the skills that call it decide whether a transition is
authorised. Python 3 standard library only.

Verbs:
  transition ISSUE --state STATE [--comment-file PATH | --comment TEXT]
             [--pr URL_OR_SHA] [--allow-backward] [--execute]

ISSUE is `12`, `#12` or `owner/repo#12` (the last adds `--repo owner/repo` to
every issue/label call). STATE is one of: triage, backlog, in-progress,
in-review, blocked, done, obsolete (`triage` is treated as `backlog`).

Without --execute nothing is written; the plan JSON still shows what would run.

Exit codes:
  0  success (including a no-op and an allowed dry run)
  1  argument error, issue not found, transition refused, or write failure
  2  `gh` not installed or not authenticated (degraded; no JSON on stdout)

Usage:
  python3 scripts/github_cli.py transition 12 --state in-review --execute
  python3 scripts/github_cli.py transition 12 --state done --pr URL --execute
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, NoReturn

EXIT_OK = 0
EXIT_HARD_FAILURE = 1
EXIT_NO_CREDENTIALS = 2

STATES = (
    "triage",
    "backlog",
    "in-progress",
    "in-review",
    "blocked",
    "done",
    "obsolete",
)
FORWARD_ORDER = ("triage", "backlog", "in-progress", "in-review", "done")
CLOSED_STATES = ("done", "obsolete")
STATUS_LABELS = ("in-progress", "in-review", "blocked")

_ISSUE_RE = re.compile(r"^(?:(?P<repo>[^/\s#]+/[^/\s#]+)#|#)?(?P<num>\d+)$")


class CliError(RuntimeError):
    """A failure that maps to a specific exit code and stderr message."""

    def __init__(self, message: str, code: int = EXIT_HARD_FAILURE) -> None:
        """Create the error.

        Args:
            message: Text for stderr.
            code: Process exit code to return.
        """
        super().__init__(message)
        self.code = code


class _Parser(argparse.ArgumentParser):
    """ArgumentParser whose usage errors exit 1, not 2 (2 is credentials)."""

    def error(self, message: str) -> NoReturn:
        """Print usage and the message to stderr, then exit 1.

        Args:
            message: The argparse error message.
        """
        self.print_usage(sys.stderr)
        self.exit(EXIT_HARD_FAILURE, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser.

    Returns:
        The configured parser with the `transition` subcommand.
    """
    parser = _Parser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(
        dest="verb", required=True, parser_class=_Parser
    )
    tr = sub.add_parser("transition", help="move an issue to a canonical state")
    tr.add_argument("issue", help="12, #12 or owner/repo#12")
    tr.add_argument("--state", required=True, help="|".join(STATES))
    tr.add_argument("--comment", help="comment body")
    tr.add_argument(
        "--comment-file", help="read the comment body from this file"
    )
    tr.add_argument("--pr", help="PR URL or commit SHA (done only)")
    tr.add_argument("--allow-backward", action="store_true")
    tr.add_argument("--execute", action="store_true")
    return parser


def parse_issue(ref: str) -> tuple[str | None, str]:
    """Split an issue reference into (repo or None, number string).

    Args:
        ref: The issue reference as given on the command line.

    Returns:
        A tuple of the `owner/repo` string (or None) and the number.

    Raises:
        CliError: the reference is not `12`, `#12` or `owner/repo#12`.
    """
    match = _ISSUE_RE.match(ref)
    if not match:
        raise CliError(
            f"invalid issue reference: {ref!r} (use 12, #12 or owner/repo#12)"
        )
    return match.group("repo"), match.group("num")


def derive_state(issue: dict[str, Any]) -> str:
    """Map `gh issue view` JSON to a canonical state (never `triage`).

    Args:
        issue: Parsed `gh issue view --json state,stateReason,labels` output.

    Returns:
        The canonical state name.
    """
    if str(issue.get("state", "")).upper() == "CLOSED":
        reason = str(issue.get("stateReason") or "").upper()
        return "done" if reason == "COMPLETED" else "obsolete"
    names = {label.get("name") for label in issue.get("labels") or []}
    for state in ("blocked", "in-review", "in-progress"):
        if state in names:
            return state
    return "backlog"


def is_backward(current: str, target: str) -> bool:
    """Say whether moving from `current` to `target` is backward.

    Args:
        current: The issue's canonical state now.
        target: The requested canonical state.

    Returns:
        True when the transition counts as backward.
    """
    if current in CLOSED_STATES:
        return True
    if current in FORWARD_ORDER and target in FORWARD_ORDER:
        return FORWARD_ORDER.index(target) < FORWARD_ORDER.index(current)
    return False


class Gh:
    """Runs `gh` commands, adding `--repo` when a repo was given.

    Attributes:
        repo: `owner/repo` to pass as `--repo`, or None for the current repo.
    """

    def __init__(self, repo: str | None) -> None:
        """Store the optional `owner/repo`.

        Args:
            repo: `owner/repo`, or None to use the current directory's repo.
        """
        self.repo = repo

    def run(self, args: list[str]) -> subprocess.CompletedProcess:
        """Run `gh <args> [--repo R]`, capturing text output.

        Args:
            args: The `gh` arguments after the program name.

        Returns:
            The completed process (non-zero exit codes are not raised).
        """
        argv = ["gh", *args]
        if self.repo:
            argv += ["--repo", self.repo]
        return subprocess.run(argv, capture_output=True, text=True, check=False)


def check_credentials() -> None:
    """Check that `gh` is installed and authenticated.

    Raises:
        CliError: With exit code 2 when `gh` is missing or not logged in.
    """
    if shutil.which("gh") is None:
        raise CliError(
            "gh is not installed (https://cli.github.com)", EXIT_NO_CREDENTIALS
        )
    try:
        proc = subprocess.run(
            ["gh", "auth", "status"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise CliError(f"cannot run gh: {exc}", EXIT_NO_CREDENTIALS) from exc
    if proc.returncode != 0:
        raise CliError(
            "gh is not authenticated (run `gh auth login`)", EXIT_NO_CREDENTIALS
        )


def read_issue(gh: Gh, number: str) -> dict[str, Any]:
    """Read the issue; any failure (including not found) is a hard failure.

    Args:
        gh: The `gh` runner.
        number: The issue number.

    Returns:
        The parsed `gh issue view` JSON object.

    Raises:
        CliError: The issue cannot be read or the output is not a JSON object.
    """
    proc = gh.run(
        ["issue", "view", number, "--json", "state,stateReason,labels"]
    )
    if proc.returncode != 0:
        raise CliError(
            f"issue {number} not found or unreadable: {proc.stderr.strip()}"
        )
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise CliError(f"issue {number}: unparseable gh output") from exc
    if not isinstance(data, dict):
        raise CliError(f"issue {number}: unexpected gh output")
    return data


def label_exists(gh: Gh, name: str) -> bool:
    """Say whether `name` exists exactly (case-sensitive) in the repo.

    Args:
        gh: The `gh` runner.
        name: The label name to look for.

    Returns:
        True when the label exists.

    Raises:
        CliError: The label list cannot be read or parsed.
    """
    proc = gh.run(["label", "list", "--limit", "1000", "--json", "name"])
    if proc.returncode != 0:
        raise CliError(f"cannot list labels: {proc.stderr.strip()}")
    try:
        return name in {item.get("name") for item in json.loads(proc.stdout)}
    except (json.JSONDecodeError, AttributeError) as exc:
        raise CliError("unparseable label list from gh") from exc


def read_comment(args: argparse.Namespace) -> str | None:
    """Return the user-supplied comment text, or None if none was given.

    Args:
        args: Parsed arguments.

    Returns:
        The `--comment` text, the exact UTF-8 content of `--comment-file`,
        or None.

    Raises:
        CliError: The comment file is unreadable or not valid UTF-8.
    """
    if args.comment_file is not None:
        try:
            with open(args.comment_file, "rb") as handle:
                return handle.read().decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise CliError(
                f"cannot read comment file {args.comment_file}: {exc}"
            ) from exc
    return args.comment


def validate_args(args: argparse.Namespace) -> tuple[str, str | None]:
    """Run check 1 (argument errors).

    Args:
        args: Parsed arguments.

    Returns:
        A tuple of the requested state and the comment text (or None).

    Raises:
        CliError: Any check-1 argument error.
    """
    if args.state not in STATES:
        raise CliError(
            f"unknown --state {args.state!r}; "
            f"expected one of {', '.join(STATES)}"
        )
    if args.comment is not None and args.comment_file is not None:
        raise CliError("--comment and --comment-file are mutually exclusive")
    comment = read_comment(args)
    if comment is not None and not comment.strip():
        raise CliError("comment must not be empty or whitespace-only")
    if args.pr is not None and args.state != "done":
        raise CliError("--pr is only valid with --state done")
    if args.pr is not None and not args.pr.strip():
        raise CliError("--pr must not be empty")
    return args.state, comment


def build_comment(
    state: str, comment: str | None, pr: str | None
) -> str | None:
    """Compute the final comment body.

    Args:
        state: The target state.
        comment: The user-supplied comment text, or None.
        pr: The `--pr` value, or None.

    Returns:
        The body to post, or None when no comment will be posted.
    """
    if state == "done":
        if comment is None:
            return f"Merged: {pr}"
        return comment + f"\n\nMerged: {pr}"
    return comment


def plan_labels(
    current: dict[str, Any], target: str
) -> tuple[list[str], list[str]]:
    """Compute the label changes for a target state.

    Args:
        current: Parsed `gh issue view` JSON.
        target: The target canonical state.

    Returns:
        A tuple of (labels_add, labels_remove).
    """
    have = {label.get("name") for label in current.get("labels") or []}
    own = target if target in STATUS_LABELS else None
    remove = [name for name in STATUS_LABELS if name in have and name != own]
    add = [own] if own and own not in have else []
    return add, remove


def _run_step(gh: Gh, argv: list[str]) -> str | None:
    """Run one write call.

    Args:
        gh: The `gh` runner.
        argv: The `gh` arguments after the program name.

    Returns:
        None on success, else a failure message.
    """
    try:
        proc = gh.run(argv)
    except OSError as exc:
        return str(exc)
    if proc.returncode != 0:
        return proc.stderr.strip() or f"exit {proc.returncode}"
    return None


def execute_plan(
    gh: Gh, number: str, plan: dict[str, Any], current: str, target: str
) -> None:
    """Apply the plan: reopen, edit, close, then comment.

    Args:
        gh: The `gh` runner.
        number: The issue number.
        plan: The plan dictionary (labels and comment are read from it).
        current: The issue's canonical state before the change.
        target: The target canonical state.

    Raises:
        CliError: a step failed; the message names it and says whether the
            state change was applied.
    """
    steps: list[tuple[str, list[str]]] = []
    # `gh issue close` on a closed issue is a silent no-op, so any change
    # away from a closed state reopens first (closed -> other closed too).
    reopened = current in CLOSED_STATES
    if reopened:
        steps.append(("reopen", ["issue", "reopen", number]))
    if plan["labels_add"] or plan["labels_remove"]:
        edit = ["issue", "edit", number]
        if plan["labels_add"]:
            edit += ["--add-label", ",".join(plan["labels_add"])]
        if plan["labels_remove"]:
            edit += ["--remove-label", ",".join(plan["labels_remove"])]
        steps.append(("edit labels", edit))
    if target in CLOSED_STATES:
        reason = "completed" if target == "done" else "not planned"
        steps.append(("close", ["issue", "close", number, "--reason", reason]))

    for index, (name, argv) in enumerate(steps):
        failure = _run_step(gh, argv)
        if failure is not None:
            applied = "partially applied" if index else "not applied"
            note = ""
            if reopened and index > 0 and target in CLOSED_STATES:
                note = "; the issue was left reopened"
            raise CliError(
                f"step '{name}' failed ({failure}); "
                f"state change {applied}{note}"
            )

    if plan["comment"] is None:
        return
    applied = "state change applied" if steps else "no state change was needed"
    tmp = tempfile.NamedTemporaryFile(suffix=".md", delete=False)
    try:
        with tmp:
            tmp.write(plan["comment"].encode("utf-8"))
        failure = _run_step(
            gh, ["issue", "comment", number, "--body-file", tmp.name]
        )
        if failure is not None:
            raise CliError(f"step 'comment' failed ({failure}); {applied}")
    finally:
        os.unlink(tmp.name)


def _emit(plan: dict[str, Any]) -> None:
    """Print the plan as one JSON object on stdout.

    Args:
        plan: The plan dictionary.
    """
    print(json.dumps(plan, ensure_ascii=False), flush=True)


def transition(args: argparse.Namespace) -> int:
    """Run checks 1-6, print the plan JSON, and optionally execute it.

    Args:
        args: Parsed arguments.

    Returns:
        The process exit code.

    Raises:
        CliError: Any failure that maps to exit 1 or 2.
    """
    target, comment = validate_args(args)
    if target == "triage":
        target = "backlog"
    repo, number = parse_issue(args.issue)
    check_credentials()
    gh = Gh(repo)
    issue = read_issue(gh, number)
    current = derive_state(issue)
    add, remove = plan_labels(issue, target)
    plan: dict[str, Any] = {
        "issue": args.issue,
        "from": current,
        "to": target,
        "mapped_status": "closed" if target in CLOSED_STATES else "open",
        "labels_add": add,
        "labels_remove": remove,
        "comment": None,
        "execute": bool(args.execute),
        "allowed": True,
        "reason": "",
    }

    if current == target:
        plan["labels_add"] = []
        plan["labels_remove"] = []
        plan["reason"] = "already in state"
        _emit(plan)
        return EXIT_OK

    refusal: str | None = None
    if target == "done" and args.pr is None:
        refusal = "done requires --pr"
    elif is_backward(current, target) and not args.allow_backward:
        refusal = "backward transition"
    elif target in STATUS_LABELS and not label_exists(gh, target):
        refusal = f"label '{target}' does not exist in the repository"
    if refusal is not None:
        plan["allowed"] = False
        plan["labels_add"] = []
        plan["labels_remove"] = []
        plan["reason"] = refusal
        _emit(plan)
        return EXIT_HARD_FAILURE

    plan["comment"] = build_comment(target, comment, args.pr)
    _emit(plan)
    if args.execute:
        execute_plan(gh, number, plan, current, target)
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    """Run the CLI.

    Args:
        argv: Argument list; defaults to `sys.argv[1:]`.

    Returns:
        The process exit code.
    """
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:  # argparse usage error (1) or --help (0)
        return exc.code if isinstance(exc.code, int) else EXIT_HARD_FAILURE
    try:
        return transition(args)
    except CliError as exc:
        print(f"github_cli: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
