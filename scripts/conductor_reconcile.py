#!/usr/bin/env python3
"""Read-only drift reconciler for Conductor projects (Linear or GitHub).

Compares the tracker (the source of truth for lifecycle status) with merged
PRs and local ``plan.md`` files, then prints one JSON object describing
drift. It never writes to the tracker, to git or to any file; it only
suggests commands.

Usage:
  python3 scripts/conductor_reconcile.py --workspace . \
      [--limit 30] [--stale-days 14]

Exit codes:
  0  completed (whatever it found), including ``{"backend": null}``
  1  invalid setup (both tracker files, bad ``Done policy``, missing team
     id, unreadable tracker file) or a hard API failure
  2  credentials missing (``LINEAR_API_KEY``, or ``gh`` unusable on GitHub)

Python 3 standard library only; standalone (copied one by one into projects).
"""

from __future__ import annotations

import argparse
import datetime as dt
import http.client
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, NoReturn, Optional

GRAPHQL_URL = "https://api.linear.app/graphql"
ISSUE_LIMIT = 250
INIT_PR_PREFIX = "chore(conductor): initialize track"
DONE_POLICIES = ("explicit", "on-merge")

_MAX_ATTEMPTS = 4
_BACKOFF_SECONDS = (2, 4, 8)

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_NO_CREDENTIALS = 2

# Linear workflow state name (lowercase) -> canonical state.
_LINEAR_STATE_MAP = {
    "triage": "triage",
    "backlog": "backlog",
    "in progress": "in-progress",
    "in review": "in-review",
    "blocked": "blocked",
    "done": "done",
    "canceled": "obsolete",
}
_BUCKETS = ("triage", "backlog", "in-progress", "in-review", "blocked")
_OPEN_TASK_RE = re.compile(r"^\s*- \[( |~)\]")
_CLOSE_WORD_RE = re.compile(r"\b(done|close|closed)\b", re.IGNORECASE)
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_READ_ERRORS = (OSError, UnicodeDecodeError)
# Fragment of gh's stderr when an issue does not exist (lowercase).
_GH_NOT_FOUND = "could not resolve to an issue"

_LINEAR_ISSUE_FIELDS = (
    "identifier title url updatedAt state { name type } "
    "labels { nodes { name } }"
)


class ReconcileError(RuntimeError):
    """A hard failure that surfaces as exit 1."""


class GhFailure(ReconcileError):
    """``gh`` exited non-zero (not installed is FileNotFoundError)."""


class MissingCredentials(RuntimeError):
    """Credentials are unavailable; surfaces as exit 2."""


def _now() -> dt.datetime:
    """Returns the current UTC time (patched in tests).

    Returns:
        A timezone-aware datetime.
    """
    return dt.datetime.now(dt.timezone.utc)


def _sleep(seconds: float) -> None:
    """Sleeps between retries (patched in tests).

    Args:
        seconds: How long to sleep.
    """
    time.sleep(seconds)


# --------------------------------------------------------------------------
# Transport
# --------------------------------------------------------------------------


def graphql(api_key: str, query: str, variables: Optional[dict] = None) -> dict:
    """Posts a read-only GraphQL query, retrying transient errors.

    Retries HTTP 429, 5xx and network errors with backoff.

    Args:
        api_key: The Linear API key.
        query: The GraphQL query text.
        variables: Optional query variables.

    Returns:
        The ``data`` object of the response.

    Raises:
        ReconcileError: On GraphQL errors, non-retryable HTTP errors, or
            when retries are exhausted.
    """
    payload = json.dumps({"query": query, "variables": variables or {}})
    last_exc: Optional[Exception] = None
    for attempt in range(_MAX_ATTEMPTS):
        req = urllib.request.Request(
            GRAPHQL_URL,
            data=payload.encode(),
            headers={
                "Authorization": api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code != 429 and exc.code < 500:
                detail = exc.read().decode(errors="replace") if exc.fp else ""
                raise ReconcileError(f"HTTP {exc.code}: {detail}") from exc
            last_exc = exc
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            http.client.HTTPException,
        ) as exc:
            last_exc = exc
        else:
            return _parse_graphql_body(raw)
        if attempt < _MAX_ATTEMPTS - 1:
            _sleep(_BACKOFF_SECONDS[attempt])
    raise ReconcileError(f"request failed after retries: {last_exc}")


def _parse_graphql_body(raw: bytes) -> dict:
    """Validates a GraphQL response body and returns its ``data``.

    Args:
        raw: The raw response bytes.

    Returns:
        The ``data`` object.

    Raises:
        ReconcileError: If the body is not JSON, reports errors, or has no
            ``data`` object.
    """
    try:
        body = json.loads(raw.decode())
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ReconcileError(f"invalid JSON from Linear: {exc}") from exc
    if not isinstance(body, dict):
        raise ReconcileError("unexpected response from Linear")
    if body.get("errors"):
        raise ReconcileError(json.dumps(body["errors"]))
    data = body.get("data")
    if not isinstance(data, dict):
        raise ReconcileError("response from Linear has no data")
    return data


def run_gh(workspace: Path, args: list[str]) -> Any:
    """Runs ``gh <args>`` in the workspace and returns parsed JSON.

    Args:
        workspace: Directory used as the working directory of ``gh``.
        args: Arguments after ``gh`` (read-only subcommands only).

    Returns:
        The decoded JSON output.

    Raises:
        FileNotFoundError: If ``gh`` is not installed.
        GhFailure: If ``gh`` exits non-zero.
        ReconcileError: If ``gh`` prints invalid JSON.
    """
    proc = subprocess.run(
        ["gh", *args],
        cwd=str(workspace),
        capture_output=True,
        text=True,
        check=False,
    )
    name = " ".join(args[:2])
    if proc.returncode != 0:
        raise GhFailure(f"gh {name} failed: {proc.stderr.strip()}")
    try:
        return json.loads(proc.stdout or "null")
    except json.JSONDecodeError as exc:
        raise ReconcileError(f"gh {name}: invalid JSON") from exc


# --------------------------------------------------------------------------
# Tracker file and ids
# --------------------------------------------------------------------------


def parse_field_table(text: str) -> dict[str, str]:
    """Returns ``{lowercase field: value}`` from markdown table rows.

    Args:
        text: Markdown text of a tracker file.

    Returns:
        Lowercase field names mapped to values, with ``*`` and backticks
        stripped.
    """
    fields: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [
            c.replace("*", "").replace("`", "").strip()
            for c in line.strip("|").split("|")
        ]
        if len(cells) >= 2:
            fields[cells[0].lower()] = cells[1]
    return fields


def github_number(value: Any) -> Optional[int]:
    """Reduces ``owner/repo#12`` / ``#12`` / ``12`` to the number.

    Args:
        value: A GitHub issue reference.

    Returns:
        The issue number, or None if there is no trailing number.
    """
    match = re.search(r"(\d+)\s*$", str(value))
    return int(match.group(1)) if match else None


def normalise_id(backend: str, value: Any) -> Optional[str]:
    """Returns the canonical key for a tracker id (``CON-12`` or ``12``).

    Args:
        backend: ``"linear"`` or ``"github"``.
        value: The raw id from ``metadata.json``.

    Returns:
        The normalised key, or None when there is no usable id.
    """
    if value is None or value == "":
        return None
    if backend == "github":
        number = github_number(value)
        return str(number) if number is not None else None
    return str(value).strip().upper() or None


def display_id(backend: str, key: str) -> str:
    """Renders a key for JSON output (``#12`` for GitHub).

    Args:
        backend: ``"linear"`` or ``"github"``.
        key: A normalised key.

    Returns:
        The id as shown in the report.
    """
    return f"#{key}" if backend == "github" else key


def id_in_text(backend: str, key: str, text: str) -> bool:
    """Applies the issue-reference adjacency rule to free text.

    Args:
        backend: ``"linear"`` or ``"github"``.
        key: A normalised key.
        text: The text to search.

    Returns:
        True if the id appears, not adjacent to another alphanumeric.
    """
    if backend == "github":
        pattern = rf"(?<![\w/])#{re.escape(key)}(?![A-Za-z0-9])"
    else:
        pattern = rf"(?<![A-Za-z0-9]){re.escape(key)}(?![A-Za-z0-9])"
    return re.search(pattern, text or "", re.IGNORECASE) is not None


def id_in_branch(key: str, branch: str) -> bool:
    """Checks whether a branch segment is, or starts with, the id.

    Args:
        key: A normalised key.
        branch: The PR head branch name.

    Returns:
        True when a ``/``-separated segment equals the lowercased id or
        starts with it followed by ``-``.
    """
    wanted = key.lower()
    for segment in (branch or "").lower().split("/"):
        if segment == wanted or segment.startswith(wanted + "-"):
            return True
    return False


def pr_references(backend: str, key: str, pr: dict) -> bool:
    """Checks whether a PR references the issue (title, body or branch).

    Args:
        backend: ``"linear"`` or ``"github"``.
        key: A normalised key.
        pr: A PR object from ``gh pr list``.

    Returns:
        True if the PR references the issue.
    """
    return (
        id_in_text(backend, key, pr.get("title") or "")
        or id_in_text(backend, key, pr.get("body") or "")
        or id_in_branch(key, pr.get("headRefName") or "")
    )


def is_init_pr(pr: dict) -> bool:
    """Checks for a Conductor track-initialisation PR.

    Args:
        pr: A PR object from ``gh pr list``.

    Returns:
        True if the title starts with the init-PR prefix.
    """
    return (pr.get("title") or "").startswith(INIT_PR_PREFIX)


# --------------------------------------------------------------------------
# Tracks and plans
# --------------------------------------------------------------------------


class Track:
    """A track directory: metadata and plan lines."""

    def __init__(self, directory: Path, metadata: dict) -> None:
        """Reads the plan of a track.

        Args:
            directory: The track directory.
            metadata: The parsed ``metadata.json`` (empty if unusable).
        """
        self.metadata = metadata
        self.dir_name: str = directory.name
        self.track_id: str = str(metadata.get("track_id") or directory.name)
        try:
            text = (directory / "plan.md").read_text(encoding="utf-8")
        except _READ_ERRORS:
            text = ""
        self.plan_lines = text.splitlines()


def load_tracks(conductor: Path, subdir: str) -> list[Track]:
    """Loads every ``<subdir>/*/metadata.json``, sorted by directory name.

    Unreadable, non-UTF-8, invalid or non-object metadata is treated as
    empty (the track has no issue id).

    Args:
        conductor: The ``conductor/`` directory.
        subdir: ``"tracks"`` or ``"archive"``.

    Returns:
        The tracks found.
    """
    tracks: list[Track] = []
    for meta_path in sorted((conductor / subdir).glob("*/metadata.json")):
        try:
            metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        except (*_READ_ERRORS, json.JSONDecodeError):
            metadata = {}
        if not isinstance(metadata, dict):
            metadata = {}
        tracks.append(Track(meta_path.parent, metadata))
    return tracks


def heading_scopes(
    backend: str, lines: list[str]
) -> dict[str, list[tuple[int, int]]]:
    """Maps annotated issue keys to the line ranges under their heading.

    Args:
        backend: ``"linear"`` or ``"github"``.
        lines: The lines of a ``plan.md``.

    Returns:
        Issue key mapped to ``(start, end)`` ranges; a range ends at the
        next heading of the same or higher level.
    """
    if backend == "github":
        annotation = re.compile(r"\(#(\d+)\)")
    else:
        annotation = re.compile(r"\(([A-Za-z][A-Za-z0-9]*-\d+)\)")
    headings = []
    for index, line in enumerate(lines):
        match = _HEADING_RE.match(line)
        if match:
            headings.append((index, len(match.group(1)), match.group(2)))
    scopes: dict[str, list[tuple[int, int]]] = {}
    for pos, (index, level, text) in enumerate(headings):
        end = len(lines)
        for later_index, later_level, _ in headings[pos + 1 :]:
            if later_level <= level:
                end = later_index
                break
        for found in annotation.findall(text):
            key = found.upper() if backend == "linear" else found
            scopes.setdefault(key, []).append((index + 1, end))
    return scopes


def count_open_tasks(
    backend: str,
    key: str,
    lines: list[str],
    span: Optional[tuple[int, int]] = None,
) -> int:
    """Counts open plan tasks, ignoring close-out tasks for ``key``.

    Args:
        backend: ``"linear"`` or ``"github"``.
        key: The issue key whose close-out tasks are ignored.
        lines: The lines of a ``plan.md``.
        span: Optional ``(start, end)`` range to restrict the count to.

    Returns:
        The number of open tasks.
    """
    start, end = span if span else (0, len(lines))
    count = 0
    for line in lines[start:end]:
        if not _OPEN_TASK_RE.match(line):
            continue
        if id_in_text(backend, key, line) and _CLOSE_WORD_RE.search(line):
            continue
        count += 1
    return count


class TrackIndex:
    """Resolves an issue to its ``track_id`` and open plan task count."""

    def __init__(
        self, backend: str, active: list[Track], archived: list[Track]
    ) -> None:
        """Creates the index.

        Args:
            backend: ``"linear"`` or ``"github"``.
            active: Tracks in ``conductor/tracks/``.
            archived: Tracks in ``conductor/archive/``.
        """
        self.backend = backend
        self.active = active
        self.archived = archived

    def metadata_key(self, track: Track) -> Optional[str]:
        """Returns the issue key a track's ``metadata.json`` names.

        Args:
            track: The track.

        Returns:
            The normalised key, or None.
        """
        field = "github" if self.backend == "github" else "linear"
        return normalise_id(self.backend, track.metadata.get(field))

    def track_id(self, key: str) -> Optional[str]:
        """Returns the track naming ``key``; tracks/ before archive/.

        Args:
            key: A normalised key.

        Returns:
            The ``track_id``, or None if no track names the issue.
        """
        for group in (self.active, self.archived):
            for track in group:
                if self.metadata_key(track) == key:
                    return track.track_id
            for track in group:
                if key in heading_scopes(self.backend, track.plan_lines):
                    return track.track_id
        return None

    def open_tasks(self, key: str) -> int:
        """Counts open plan tasks for ``key`` in ``conductor/tracks/``.

        Args:
            key: A normalised key.

        Returns:
            The number of open tasks across all tracks naming the issue.
        """
        total = 0
        for track in self.active:
            if self.metadata_key(track) == key:
                total += count_open_tasks(self.backend, key, track.plan_lines)
                continue
            scopes = heading_scopes(self.backend, track.plan_lines)
            for span in scopes.get(key, []):
                total += count_open_tasks(
                    self.backend, key, track.plan_lines, span
                )
        return total


# --------------------------------------------------------------------------
# Tracker data
# --------------------------------------------------------------------------


def linear_canonical(state: dict) -> Optional[str]:
    """Maps a Linear workflow state to a canonical state.

    Args:
        state: The ``{name, type}`` object of an issue.

    Returns:
        The canonical state, or None when the name is not mapped.
    """
    if state.get("type") == "completed":
        return "done"
    if state.get("type") == "canceled":
        return "obsolete"
    return _LINEAR_STATE_MAP.get(str(state.get("name", "")).lower())


def linear_open_issues(api_key: str, team_id: str) -> list[dict]:
    """Fetches open issues (state type not completed/canceled), first 250.

    Args:
        api_key: The Linear API key.
        team_id: The team id from ``conductor/linear.md``.

    Returns:
        Normalised issue dicts.

    Raises:
        ReconcileError: If the request fails.
    """
    query = (
        "query($team: ID!, $first: Int!) { issues(first: $first, filter: "
        "{ team: { id: { eq: $team } }, "
        'state: { type: { nin: ["completed", "canceled"] } } }) '
        "{ nodes { "
        + _LINEAR_ISSUE_FIELDS
        + " children(first: 1) { nodes { id } } } } }"
    )
    data = graphql(api_key, query, {"team": team_id, "first": ISSUE_LIMIT})
    issues = []
    try:
        for node in data["issues"]["nodes"]:
            label_nodes = (node.get("labels") or {}).get("nodes", [])
            issues.append(
                {
                    "key": node["identifier"].upper(),
                    "title": node.get("title", ""),
                    "url": node.get("url", ""),
                    "updatedAt": node.get("updatedAt"),
                    "state": linear_canonical(node.get("state") or {}),
                    "labels": [n["name"] for n in label_nodes],
                    "is_epic": bool((node.get("children") or {}).get("nodes")),
                }
            )
    except (KeyError, TypeError, AttributeError) as exc:
        raise ReconcileError(f"unexpected issue list shape: {exc!r}") from exc
    return issues


def linear_lookup(api_key: str, identifier: str) -> Optional[dict]:
    """Looks an issue up by identifier.

    Args:
        api_key: The Linear API key.
        identifier: An identifier such as ``CON-12``.

    Returns:
        ``{title, url, state}``, or None when the issue is not found.

    Raises:
        ReconcileError: On any failure other than not found.
    """
    query = (
        "query($id: String!) { issue(id: $id) { "
        + _LINEAR_ISSUE_FIELDS
        + " } }"
    )
    try:
        data = graphql(api_key, query, {"id": identifier})
    except ReconcileError as exc:
        if "not found" in str(exc).lower():
            return None
        raise
    node = data.get("issue")
    if not node:
        return None
    try:
        return {
            "title": node.get("title", ""),
            "url": node.get("url", ""),
            "state": linear_canonical(node.get("state") or {}),
        }
    except (TypeError, AttributeError) as exc:
        raise ReconcileError(f"unexpected issue shape: {exc!r}") from exc


def github_state(labels: list[str]) -> str:
    """Derives the canonical state of an open GitHub issue.

    Args:
        labels: The issue's label names.

    Returns:
        The canonical state.
    """
    for label in ("blocked", "in-review", "in-progress"):
        if label in labels:
            return label
    return "backlog"


def github_open_issues(workspace: Path) -> list[dict]:
    """Fetches open GitHub issues via ``gh issue list``.

    Args:
        workspace: The project root.

    Returns:
        Normalised issue dicts.

    Raises:
        FileNotFoundError: If ``gh`` is not installed.
        ReconcileError: If ``gh`` fails.
    """
    data = run_gh(
        workspace,
        [
            "issue",
            "list",
            "--state",
            "open",
            "--limit",
            str(ISSUE_LIMIT),
            "--json",
            "number,title,url,labels,updatedAt",
        ],
    )
    issues = []
    try:
        for node in data or []:
            labels = [label["name"] for label in node.get("labels", [])]
            issues.append(
                {
                    "key": str(node["number"]),
                    "title": node.get("title", ""),
                    "url": node.get("url", ""),
                    "updatedAt": node.get("updatedAt"),
                    "state": github_state(labels),
                    "labels": labels,
                    "is_epic": bool(
                        node.get("subIssues")
                        or (
                            (node.get("subIssuesSummary") or {}).get("total")
                            or 0
                        )
                        > 0
                    ),
                }
            )
    except (KeyError, TypeError, AttributeError) as exc:
        raise ReconcileError(f"unexpected issue list shape: {exc!r}") from exc
    return issues


def github_lookup(workspace: Path, number: str) -> Optional[dict]:
    """Looks a GitHub issue up with ``gh issue view``.

    Args:
        workspace: The project root.
        number: The issue number.

    Returns:
        ``{title, url, state}``, or None when the issue does not exist.

    Raises:
        FileNotFoundError: If ``gh`` is not installed.
        GhFailure: If ``gh`` fails for any reason other than the issue not
            existing (for example network or authentication errors).
        ReconcileError: If ``gh`` output is not a JSON object.
    """
    try:
        data = run_gh(
            workspace,
            ["issue", "view", number, "--json", "state,stateReason,title,url"],
        )
    except GhFailure as exc:
        if _GH_NOT_FOUND in str(exc).lower():
            return None
        raise
    if not isinstance(data, dict):
        raise ReconcileError("gh issue view: unexpected output")
    state = "backlog"
    if str(data.get("state", "")).upper() == "CLOSED":
        reason = str(data.get("stateReason", "")).upper()
        state = "done" if reason == "COMPLETED" else "obsolete"
    return {
        "title": data.get("title", ""),
        "url": data.get("url", ""),
        "state": state,
    }


def fetch_prs(workspace: Path, limit: int) -> list[dict]:
    """Fetches merged PRs with ``gh pr list``.

    Args:
        workspace: The project root.
        limit: Maximum number of PRs.

    Returns:
        The PR objects.

    Raises:
        FileNotFoundError: If ``gh`` is not installed.
        GhFailure: If ``gh`` exits non-zero.
        ReconcileError: If the output is not a list of objects.
    """
    data = run_gh(
        workspace,
        [
            "pr",
            "list",
            "--state",
            "merged",
            "--limit",
            str(limit),
            "--json",
            "number,title,body,headRefName,mergedAt,url",
        ],
    )
    data = data or []
    if not isinstance(data, list) or not all(
        isinstance(item, dict) for item in data
    ):
        raise ReconcileError("gh pr list: unexpected output")
    return data


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def _item(backend: str, issue: dict, index: TrackIndex) -> dict:
    """Builds the standard ``{id, title, url, track_id}`` report item.

    Args:
        backend: ``"linear"`` or ``"github"``.
        issue: A normalised issue.
        index: The track index.

    Returns:
        The report item.
    """
    return {
        "id": display_id(backend, issue["key"]),
        "title": issue["title"],
        "url": issue["url"],
        "track_id": index.track_id(issue["key"]),
    }


def _parse_time(value: Optional[str]) -> Optional[dt.datetime]:
    """Parses an ISO 8601 timestamp.

    Args:
        value: The timestamp text, possibly ending in ``Z``.

    Returns:
        A timezone-aware datetime, or None if missing or invalid.
    """
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed


def _bucket(backend: str, issue: dict) -> str:
    """Chooses the state bucket of an open issue.

    Args:
        backend: ``"linear"`` or ``"github"``.
        issue: A normalised issue.

    Returns:
        A canonical open state; unmapped states go to ``backlog``.
    """
    if backend == "linear" and any(
        name.lower() == "blocked" for name in issue["labels"]
    ):
        return "blocked"
    return issue["state"] if issue["state"] in _BUCKETS else "backlog"


def _merge_drift(
    backend: str, issues: list[dict], prs: list[dict], index: TrackIndex
) -> tuple[list[dict], list[dict]]:
    """Finds issues referenced by merged PRs.

    Args:
        backend: ``"linear"`` or ``"github"``.
        issues: Open issues.
        prs: Merged PRs.
        index: The track index.

    Returns:
        A tuple ``(reconcile_candidates, merged_but_active)``.
    """
    cli = "github_cli.py" if backend == "github" else "linear_cli.py"
    candidates: list[dict] = []
    active: list[dict] = []
    for issue in issues:
        key = issue["key"]
        matches = [p for p in prs if pr_references(backend, key, p)]
        if not matches:
            continue
        item = _item(backend, issue, index)
        real = [p for p in matches if not is_init_pr(p)]
        if not real:
            active.append({**item, "why": "init_pr_only"})
        elif index.open_tasks(key) > 0:
            active.append({**item, "why": "open_plan_tasks"})
        else:
            latest = max(real, key=lambda p: p.get("mergedAt") or "")
            url = latest.get("url", "")
            command = (
                f"python3 scripts/{cli} transition {key} --state done "
                f"--pr {url} --execute"
            )
            candidates.append({**item, "pr_url": url, "command": command})
    return candidates, active


def _track_drift(
    backend: str,
    open_keys: set[str],
    index: TrackIndex,
    track_issues: dict[str, Optional[dict]],
) -> tuple[list[dict], list[dict], list[dict]]:
    """Finds track-level drift.

    Args:
        backend: ``"linear"`` or ``"github"``.
        open_keys: Keys of the open issues.
        index: The track index.
        track_issues: Looked-up issues by key (None when not found).

    Returns:
        A tuple ``(done_with_open_plan, track_without_issue,
        finished_track_not_archived)``.
    """
    done_open: list[dict] = []
    no_issue: list[dict] = []
    unarchived: list[dict] = []
    for track in index.active:
        key = index.metadata_key(track)
        if key is None:
            no_issue.append({"track_id": track.track_id, "issue_id": None})
            continue
        if key in open_keys:
            continue
        found = track_issues.get(key)
        issue_id = display_id(backend, key)
        if found is None:
            no_issue.append({"track_id": track.track_id, "issue_id": issue_id})
        elif found["state"] in ("done", "obsolete"):
            unarchived.append(
                {
                    "id": issue_id,
                    "title": found["title"],
                    "url": found["url"],
                    "track_id": track.track_id,
                    "state": found["state"],
                    "command": (
                        f"git mv conductor/tracks/{track.dir_name} "
                        f"conductor/archive/{track.dir_name}"
                    ),
                }
            )
            if found["state"] == "done" and count_open_tasks(
                backend, key, track.plan_lines
            ):
                done_open.append(
                    {
                        "id": issue_id,
                        "title": found["title"],
                        "url": found["url"],
                        "track_id": track.track_id,
                    }
                )
    return done_open, no_issue, unarchived


def build_report(
    backend: str,
    policy: str,
    issues: list[dict],
    truncated: bool,
    prs: Optional[list[dict]],
    index: TrackIndex,
    track_issues: dict[str, Optional[dict]],
    stale_days: int,
) -> dict:
    """Assembles the JSON report from already-fetched data (no I/O).

    Args:
        backend: ``"linear"`` or ``"github"``.
        policy: The Done policy.
        issues: Open issues.
        truncated: Whether the issue list hit the fetch limit.
        prs: Merged PRs, or None when unavailable.
        index: The track index.
        track_issues: Looked-up issues by key (None when not found).
        stale_days: Days after which in-progress issues are stale.

    Returns:
        The report dict.
    """
    report: dict[str, Any] = {
        "backend": backend,
        "done_policy": policy,
        "truncated": truncated,
        "prs_available": prs is not None,
    }
    buckets: dict[str, list[dict]] = {name: [] for name in _BUCKETS}
    bucket_of: dict[str, str] = {}
    for issue in issues:
        bucket_of[issue["key"]] = _bucket(backend, issue)
        buckets[bucket_of[issue["key"]]].append(_item(backend, issue, index))
    for name in _BUCKETS:
        report[name.replace("-", "_")] = buckets[name]

    report["reconcile_candidates"], report["merged_but_active"] = _merge_drift(
        backend, issues, prs or [], index
    )
    report["done_with_open_plan"], no_issue, unarchived = _track_drift(
        backend, {i["key"] for i in issues}, index, track_issues
    )
    report["finished_track_not_archived"] = unarchived

    now = _now()
    cutoff = now - dt.timedelta(days=stale_days)
    report["stale_in_progress"] = [
        _item(backend, i, index)
        for i in issues
        if bucket_of[i["key"]] == "in-progress"
        and (_parse_time(i["updatedAt"]) or now) < cutoff
    ]
    report["in_progress_without_track"] = [
        item
        for item in (
            _item(backend, i, index)
            for i in issues
            if bucket_of[i["key"]] in ("in-progress", "in-review")
        )
        if item["track_id"] is None
    ]
    report["epics_without_track"] = [
        _item(backend, i, index)
        for i in issues
        if i.get("is_epic")
        and bucket_of[i["key"]] == "in-progress"
        and not any(index.metadata_key(t) == i["key"] for t in index.active)
    ]
    report["track_without_issue"] = no_issue
    return report


def run(workspace: Path, limit: int, stale_days: int) -> dict:
    """Runs the full reconcile.

    Args:
        workspace: The project root.
        limit: Maximum number of merged PRs to fetch.
        stale_days: Days after which in-progress issues are stale.

    Returns:
        The report dict, or ``{"backend": None}`` without a tracker file.

    Raises:
        ReconcileError: On invalid setup or API failure.
        MissingCredentials: If credentials are unavailable.
    """
    conductor = workspace / "conductor"
    linear_file = conductor / "linear.md"
    github_file = conductor / "github.md"
    if linear_file.is_file() and github_file.is_file():
        raise ReconcileError(
            "both conductor/linear.md and conductor/github.md exist"
        )
    if not linear_file.is_file() and not github_file.is_file():
        return {"backend": None}
    backend = "linear" if linear_file.is_file() else "github"
    tracker_file = linear_file if backend == "linear" else github_file
    try:
        text = tracker_file.read_text(encoding="utf-8")
    except _READ_ERRORS as exc:
        raise ReconcileError(f"cannot read {tracker_file.name}: {exc}") from exc
    fields = parse_field_table(text)
    policy = (fields.get("done policy") or "explicit").lower()
    if policy not in DONE_POLICIES:
        raise ReconcileError(f"invalid Done policy: {policy!r}")

    api_key = ""
    team_id = ""
    if backend == "linear":
        team_id = fields.get("team id", "")
        if not team_id:
            raise ReconcileError("Team id missing from conductor/linear.md")
        api_key = os.environ.get("LINEAR_API_KEY", "")
        if not api_key:
            raise MissingCredentials("LINEAR_API_KEY is not set")

    try:
        issues = (
            linear_open_issues(api_key, team_id)
            if backend == "linear"
            else github_open_issues(workspace)
        )
    except FileNotFoundError as exc:
        raise MissingCredentials("gh is not installed") from exc
    except GhFailure as exc:
        raise MissingCredentials(str(exc)) from exc

    prs: Optional[list[dict]]
    try:
        prs = fetch_prs(workspace, limit)
    except (FileNotFoundError, GhFailure) as exc:
        if backend == "github":
            raise MissingCredentials(f"gh pr list failed: {exc}") from exc
        prs = None
    except ReconcileError:
        if backend == "github":
            raise
        prs = None

    index = TrackIndex(
        backend,
        load_tracks(conductor, "tracks"),
        load_tracks(conductor, "archive"),
    )
    open_keys = {issue["key"] for issue in issues}
    track_issues: dict[str, Optional[dict]] = {}
    for track in index.active:
        key = index.metadata_key(track)
        if key is None or key in open_keys or key in track_issues:
            continue
        try:
            track_issues[key] = (
                linear_lookup(api_key, key)
                if backend == "linear"
                else github_lookup(workspace, key)
            )
        except FileNotFoundError as exc:
            raise MissingCredentials("gh is not installed") from exc
        except GhFailure as exc:
            raise MissingCredentials(str(exc)) from exc

    return build_report(
        backend,
        policy,
        issues,
        len(issues) >= ISSUE_LIMIT,
        prs,
        index,
        track_issues,
        stale_days,
    )


class _Parser(argparse.ArgumentParser):
    """ArgumentParser whose usage errors exit 1, not 2 (2 is credentials)."""

    def error(self, message: str) -> NoReturn:
        """Prints usage and the message to stderr, then exits 1.

        Args:
            message: The argparse error message.
        """
        self.print_usage(sys.stderr)
        self.exit(EXIT_FAILURE, f"{self.prog}: error: {message}\n")


def _int_at_least(minimum: int) -> Callable[[str], int]:
    """Builds an argparse type that accepts integers >= ``minimum``.

    Args:
        minimum: The smallest accepted value.

    Returns:
        A converter for ``argparse``.
    """

    def convert(text: str) -> int:
        """Converts and range-checks one argument value.

        Args:
            text: The raw argument.

        Returns:
            The integer value.

        Raises:
            argparse.ArgumentTypeError: If not an integer >= the minimum.
        """
        try:
            value = int(text)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(
                f"not an integer: {text!r}"
            ) from exc
        if value < minimum:
            raise argparse.ArgumentTypeError(f"must be >= {minimum}")
        return value

    return convert


def main(argv: Optional[list[str]] = None) -> int:
    """CLI entry point.

    Args:
        argv: Argument list; defaults to ``sys.argv[1:]``.

    Returns:
        The process exit code.
    """
    parser = _Parser(description="Read-only Conductor drift reconciler.")
    parser.add_argument(
        "--workspace", required=True, help="project root containing conductor/"
    )
    parser.add_argument(
        "--limit",
        type=_int_at_least(1),
        default=30,
        help="merged PRs to fetch (30)",
    )
    parser.add_argument(
        "--stale-days",
        type=_int_at_least(0),
        default=14,
        help="in-progress staleness (14)",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_FAILURE
    try:
        report = run(Path(args.workspace), args.limit, args.stale_days)
    except MissingCredentials as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_NO_CREDENTIALS
    except ReconcileError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    if report.get("backend") is None:
        print(json.dumps(report))
    else:
        print(json.dumps(report, indent=2))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
