"""Tests for github_cli.py: the `transition` command, with `gh` mocked."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import github_cli  # noqa: E402

ALL_LABELS = [
    {"name": n} for n in ("in-progress", "in-review", "blocked", "bug")
]


class FakeGh:
    """Records every `gh` argv and answers from canned data."""

    def __init__(
        self,
        issue: dict[str, Any] | None = None,
        labels: list[dict[str, str]] | None = None,
        fail: set[str] | None = None,
    ) -> None:
        self.issue = issue if issue is not None else open_issue()
        self.labels = ALL_LABELS if labels is None else labels
        self.fail = fail or set()
        self.calls: list[list[str]] = []
        self.comment_bodies: list[bytes] = []

    def __call__(
        self, argv: list[str], **kwargs: Any
    ) -> subprocess.CompletedProcess:
        self.calls.append(list(argv))
        key = " ".join(argv[1:3])
        if key in self.fail:
            return subprocess.CompletedProcess(argv, 1, "", "boom")
        out = ""
        if key == "issue view":
            if self.issue is None:
                return subprocess.CompletedProcess(argv, 1, "", "not found")
            out = json.dumps(self.issue)
        elif key == "label list":
            out = json.dumps(self.labels)
        elif key == "issue comment":
            self.comment_bodies.append(
                Path(argv[argv.index("--body-file") + 1]).read_bytes()
            )
        return subprocess.CompletedProcess(argv, 0, out, "")

    @property
    def writes(self) -> list[list[str]]:
        return [
            c
            for c in self.calls
            if c[1:3]
            in (
                ["issue", "edit"],
                ["issue", "close"],
                ["issue", "reopen"],
                ["issue", "comment"],
            )
        ]


def open_issue(*labels: str) -> dict[str, Any]:
    return {
        "state": "OPEN",
        "stateReason": "",
        "labels": [{"name": n} for n in labels],
    }


def closed_issue(reason: str = "COMPLETED") -> dict[str, Any]:
    return {"state": "CLOSED", "stateReason": reason, "labels": []}


@pytest.fixture
def gh(monkeypatch: pytest.MonkeyPatch) -> FakeGh:
    fake = FakeGh()
    monkeypatch.setattr(github_cli.shutil, "which", lambda name: "/usr/bin/gh")
    monkeypatch.setattr(github_cli.subprocess, "run", fake)
    return fake


def run(
    capsys: pytest.CaptureFixture, *argv: str
) -> tuple[int, dict | None, str]:
    code = github_cli.main(["transition", *argv])
    cap = capsys.readouterr()
    return code, (json.loads(cap.out) if cap.out.strip() else None), cap.err


# --- check 1: argument errors -------------------------------------------------


@pytest.mark.parametrize(
    "argv",
    [
        ["12", "--state", "nonsense"],
        ["12", "--state", "backlog", "--comment", "a", "--comment-file", "x"],
        ["12", "--state", "in-review", "--pr", "u"],
        ["12", "--state", "done", "--pr", ""],
        ["12", "--state", "backlog", "--comment-file", "/nonexistent/file.md"],
        ["abc", "--state", "backlog"],
        ["12"],
    ],
)
def test_argument_errors_exit_1(gh: FakeGh, capsys, argv) -> None:
    code, out, err = run(capsys, *argv)
    assert code == 1 and out is None and err
    assert gh.calls == []


def test_no_subcommand_exits_1(capsys) -> None:
    assert github_cli.main([]) == 1
    assert capsys.readouterr().err


def test_help_exits_0(capsys) -> None:
    assert github_cli.main(["--help"]) == 0


def test_undecodable_comment_file_exits_1(gh: FakeGh, capsys, tmp_path) -> None:
    f = tmp_path / "c.md"
    f.write_bytes(b"\xff\xfe\x00bad")
    code, out, _ = run(
        capsys, "12", "--state", "backlog", "--comment-file", str(f)
    )
    assert code == 1 and out is None


# --- check 2: credentials / issue lookup -------------------------------------


def test_gh_not_installed_exits_2(monkeypatch, capsys) -> None:
    monkeypatch.setattr(github_cli.shutil, "which", lambda name: None)
    code, out, err = run(capsys, "12", "--state", "backlog")
    assert code == 2 and out is None and "gh" in err


def test_gh_auth_failure_exits_2(monkeypatch, capsys) -> None:
    fake = FakeGh(fail={"auth status"})
    monkeypatch.setattr(github_cli.shutil, "which", lambda name: "/usr/bin/gh")
    monkeypatch.setattr(github_cli.subprocess, "run", fake)
    code, out, err = run(capsys, "12", "--state", "backlog")
    assert code == 2 and out is None and err
    assert fake.calls == [["gh", "auth", "status"]]


def test_gh_vanishes_after_which_exits_2(monkeypatch, capsys) -> None:
    def boom(*a: Any, **k: Any) -> None:
        raise FileNotFoundError("gh")

    monkeypatch.setattr(github_cli.shutil, "which", lambda name: "/usr/bin/gh")
    monkeypatch.setattr(github_cli.subprocess, "run", boom)
    code, out, _ = run(capsys, "12", "--state", "backlog")
    assert code == 2 and out is None


def test_issue_not_found_exits_1(monkeypatch, capsys) -> None:
    fake = FakeGh()
    fake.issue = None
    monkeypatch.setattr(github_cli.shutil, "which", lambda name: "/usr/bin/gh")
    monkeypatch.setattr(github_cli.subprocess, "run", fake)
    code, out, err = run(capsys, "12", "--state", "backlog")
    assert code == 1 and out is None and "12" in err


@pytest.mark.parametrize("payload", ["not json", "[1]"])
def test_unparseable_issue_json_exits_1(monkeypatch, capsys, payload) -> None:
    def bad(argv: list[str], **kw: Any) -> subprocess.CompletedProcess:
        out = payload if argv[1:3] == ["issue", "view"] else ""
        return subprocess.CompletedProcess(argv, 0, out, "")

    monkeypatch.setattr(github_cli.shutil, "which", lambda name: "/usr/bin/gh")
    monkeypatch.setattr(github_cli.subprocess, "run", bad)
    code, out, _ = run(capsys, "12", "--state", "backlog")
    assert code == 1 and out is None


# --- check 3: same state ------------------------------------------------------


def test_same_state_is_noop(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-progress")
    code, out, _ = run(
        capsys, "12", "--state", "in-progress", "--execute", "--comment", "x"
    )
    assert code == 0
    assert out["allowed"] is True and out["reason"] == "already in state"
    assert out["comment"] is None and out["from"] == out["to"] == "in-progress"
    assert gh.writes == []


def test_triage_request_is_backlog(gh: FakeGh, capsys) -> None:
    code, out, _ = run(capsys, "12", "--state", "triage")
    assert code == 0 and out["to"] == "backlog" and out["from"] == "backlog"
    assert out["reason"] == "already in state"


def test_triage_request_moves_to_backlog(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-progress")
    code, out, _ = run(
        capsys, "12", "--state", "triage", "--allow-backward", "--execute"
    )
    assert code == 0 and out["to"] == "backlog"
    assert gh.writes == [
        ["gh", "issue", "edit", "12", "--remove-label", "in-progress"]
    ]


# --- check 4: done requires --pr ---------------------------------------------


def test_done_without_pr_refused(gh: FakeGh, capsys) -> None:
    code, out, _ = run(capsys, "12", "--state", "done", "--execute")
    assert code == 1 and out["allowed"] is False
    assert out["reason"] == "done requires --pr"
    assert out["comment"] is None
    assert gh.writes == []


# --- check 5: backward --------------------------------------------------------


def test_backward_refused_without_flag(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-review")
    code, out, _ = run(capsys, "12", "--state", "in-progress")
    assert code == 1 and out["allowed"] is False
    assert out["reason"] == "backward transition" and out["from"] == "in-review"


def test_backward_allowed_with_flag(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-review")
    code, out, _ = run(
        capsys, "12", "--state", "in-progress", "--allow-backward", "--execute"
    )
    assert code == 0 and out["allowed"] is True
    assert gh.writes == [
        [
            "gh",
            "issue",
            "edit",
            "12",
            "--add-label",
            "in-progress",
            "--remove-label",
            "in-review",
        ]
    ]


def test_from_closed_is_backward(gh: FakeGh, capsys) -> None:
    gh.issue = closed_issue()
    code, out, _ = run(capsys, "12", "--state", "in-progress")
    assert code == 1 and out["reason"] == "backward transition"


def test_blocked_to_in_progress_allowed(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("blocked")
    code, out, _ = run(capsys, "12", "--state", "in-progress", "--execute")
    assert code == 0 and out["allowed"] is True and out["from"] == "blocked"


def test_blocked_to_backlog_not_backward(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("blocked")
    code, out, _ = run(capsys, "12", "--state", "backlog")
    assert code == 0 and out["labels_remove"] == ["blocked"]


def test_to_blocked_from_in_review_not_backward(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-review")
    code, out, _ = run(capsys, "12", "--state", "blocked")
    assert code == 0 and out["labels_add"] == ["blocked"]
    assert out["labels_remove"] == ["in-review"]


def test_in_progress_to_backlog_is_backward(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-progress")
    code, out, _ = run(capsys, "12", "--state", "backlog")
    assert code == 1 and out["reason"] == "backward transition"


# --- check 6: label availability ---------------------------------------------


def test_missing_target_label_refused(gh: FakeGh, capsys) -> None:
    gh.labels = [{"name": "in-progress"}, {"name": "In-Review"}]
    gh.issue = open_issue("in-progress")
    code, out, _ = run(capsys, "12", "--state", "in-review", "--execute")
    assert (
        code == 1 and out["allowed"] is False and "in-review" in out["reason"]
    )
    assert out["comment"] is None
    assert gh.writes == []
    assert [
        "gh",
        "label",
        "list",
        "--limit",
        "1000",
        "--json",
        "name",
    ] in gh.calls


def test_label_list_failure_exits_1(gh: FakeGh, capsys) -> None:
    gh.fail = {"label list"}
    code, out, _ = run(capsys, "12", "--state", "in-progress")
    assert code == 1 and out is None


def test_label_list_bad_json_exits_1(gh: FakeGh, monkeypatch, capsys) -> None:
    def bad(argv: list[str], **kw: Any) -> subprocess.CompletedProcess:
        if argv[1:3] == ["label", "list"]:
            return subprocess.CompletedProcess(argv, 0, "nope", "")
        return gh(argv, **kw)

    monkeypatch.setattr(github_cli.subprocess, "run", bad)
    code, out, _ = run(capsys, "12", "--state", "in-progress")
    assert code == 1 and out is None


def test_label_list_not_read_for_unlabelled_target(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-progress")
    run(capsys, "12", "--state", "obsolete")
    assert not any(c[1:3] == ["label", "list"] for c in gh.calls)


# --- AC-7 ---------------------------------------------------------------------


def test_ac7_in_review_edit(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-progress")
    code, out, _ = run(capsys, "12", "--state", "in-review", "--execute")
    assert code == 0
    assert gh.writes == [
        [
            "gh",
            "issue",
            "edit",
            "12",
            "--add-label",
            "in-review",
            "--remove-label",
            "in-progress",
        ]
    ]
    assert out == {
        "issue": "12",
        "from": "in-progress",
        "to": "in-review",
        "mapped_status": "open",
        "labels_add": ["in-review"],
        "labels_remove": ["in-progress"],
        "comment": None,
        "execute": True,
        "allowed": True,
        "reason": "",
    }


def test_ac7_obsolete(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-progress")
    code, out, _ = run(capsys, "12", "--state", "obsolete", "--execute")
    assert code == 0 and out["mapped_status"] == "closed"
    assert gh.writes == [
        ["gh", "issue", "edit", "12", "--remove-label", "in-progress"],
        ["gh", "issue", "close", "12", "--reason", "not planned"],
    ]


# --- current-state derivation -------------------------------------------------


@pytest.mark.parametrize(
    "issue,expected",
    [
        (closed_issue("COMPLETED"), "done"),
        (closed_issue("NOT_PLANNED"), "obsolete"),
        (closed_issue(""), "obsolete"),
        (open_issue("blocked", "in-review", "in-progress"), "blocked"),
        (open_issue("in-review", "in-progress"), "in-review"),
        (open_issue("in-progress", "bug"), "in-progress"),
        (open_issue("bug"), "backlog"),
        (open_issue(), "backlog"),
    ],
)
def test_derive_state(issue, expected) -> None:
    assert github_cli.derive_state(issue) == expected


# --- execute ordering ---------------------------------------------------------


def test_closed_to_other_closed_reopens_then_closes(gh: FakeGh, capsys) -> None:
    """Closed -> other closed state reopens, then closes."""
    gh.issue = closed_issue()
    code, _, _ = run(
        capsys, "12", "--state", "obsolete", "--allow-backward", "--execute"
    )
    assert code == 0
    assert gh.writes == [
        ["gh", "issue", "reopen", "12"],
        ["gh", "issue", "close", "12", "--reason", "not planned"],
    ]


def test_closed_to_open_reopens_then_edits(gh: FakeGh, capsys) -> None:
    gh.issue = closed_issue()
    code, _, _ = run(
        capsys, "12", "--state", "in-progress", "--allow-backward", "--execute"
    )
    assert code == 0
    assert gh.writes == [
        ["gh", "issue", "reopen", "12"],
        ["gh", "issue", "edit", "12", "--add-label", "in-progress"],
    ]


def test_closed_to_backlog_only_reopens(gh: FakeGh, capsys) -> None:
    gh.issue = closed_issue("NOT_PLANNED")
    run(capsys, "12", "--state", "backlog", "--allow-backward", "--execute")
    assert gh.writes == [["gh", "issue", "reopen", "12"]]


def test_obsolete_to_done_reopens_closes_then_comments(
    gh: FakeGh, capsys
) -> None:
    """Obsolete -> done runs reopen, close, then the comment."""
    gh.issue = closed_issue("NOT_PLANNED")
    code, _, _ = run(
        capsys,
        "12",
        "--state",
        "done",
        "--pr",
        "u",
        "--allow-backward",
        "--execute",
    )
    assert code == 0
    assert gh.writes[:2] == [
        ["gh", "issue", "reopen", "12"],
        ["gh", "issue", "close", "12", "--reason", "completed"],
    ]
    assert [c[2] for c in gh.writes] == ["reopen", "close", "comment"]


# R2: label cleanup on a closed issue
def test_labelled_closed_issue_write_order(gh: FakeGh, capsys) -> None:
    """A labelled closed issue is reopened, edited, closed, commented."""
    gh.issue = {
        "state": "CLOSED",
        "stateReason": "COMPLETED",
        "labels": [{"name": "in-progress"}],
    }
    code, out, _ = run(
        capsys,
        "12",
        "--state",
        "obsolete",
        "--allow-backward",
        "--comment",
        "x",
        "--execute",
    )
    assert code == 0 and out["labels_remove"] == ["in-progress"]
    assert gh.writes[:3] == [
        ["gh", "issue", "reopen", "12"],
        ["gh", "issue", "edit", "12", "--remove-label", "in-progress"],
        ["gh", "issue", "close", "12", "--reason", "not planned"],
    ]
    assert [c[2] for c in gh.writes] == ["reopen", "edit", "close", "comment"]


# R3: no-op and refusal carry empty label lists
def test_noop_has_empty_label_lists(gh: FakeGh, capsys) -> None:
    """A no-op plan reports empty label lists."""
    gh.issue = open_issue("in-progress", "blocked")
    code, out, _ = run(capsys, "12", "--state", "blocked")
    assert code == 0 and out["reason"] == "already in state"
    assert out["labels_add"] == [] and out["labels_remove"] == []


@pytest.mark.parametrize(
    "state,labels,extra",
    [
        ("in-progress", ("in-review",), []),  # backward
        ("done", ("in-review",), []),  # done requires --pr
    ],
)
def test_refusal_has_empty_label_lists(
    gh: FakeGh, capsys, state, labels, extra
) -> None:
    """A refused plan reports empty label lists."""
    gh.issue = open_issue(*labels)
    code, out, _ = run(capsys, "12", "--state", state, *extra)
    assert code == 1 and out["allowed"] is False
    assert out["labels_add"] == [] and out["labels_remove"] == []


def test_missing_label_refusal_has_empty_label_lists(
    gh: FakeGh, capsys
) -> None:
    """A missing-label refusal reports empty label lists."""
    gh.labels = []
    gh.issue = open_issue("in-progress")
    code, out, _ = run(capsys, "12", "--state", "in-review")
    assert code == 1 and out["allowed"] is False
    assert out["labels_add"] == [] and out["labels_remove"] == []


# R5: empty or whitespace-only comment is an argument error
@pytest.mark.parametrize("text", ["", "   ", "\n\t "])
@pytest.mark.parametrize("state", ["in-progress", "obsolete"])
def test_empty_comment_is_argument_error(
    gh: FakeGh, capsys, text, state
) -> None:
    """An empty or whitespace --comment is an argument error."""
    code, out, err = run(capsys, "12", "--state", state, "--comment", text)
    assert code == 1 and out is None and err
    assert gh.calls == []


@pytest.mark.parametrize("text", ["", "  \n"])
def test_empty_comment_file_is_argument_error(
    gh: FakeGh, capsys, tmp_path, text
) -> None:
    """An empty or whitespace --comment-file is an argument error."""
    f = tmp_path / "c.md"
    f.write_text(text)
    code, out, err = run(
        capsys, "12", "--state", "in-progress", "--comment-file", str(f)
    )
    assert code == 1 and out is None and err
    assert gh.calls == []


def test_empty_comment_with_done_is_argument_error(gh: FakeGh, capsys) -> None:
    """An empty --comment is rejected even with --state done."""
    code, out, _ = run(
        capsys, "12", "--state", "done", "--pr", "u", "--comment", ""
    )
    assert code == 1 and out is None and gh.calls == []


def test_done_edit_then_close_then_comment(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-review")
    code, _, _ = run(capsys, "12", "--state", "done", "--pr", "u", "--execute")
    assert code == 0
    assert [c[2] for c in gh.writes] == ["edit", "close", "comment"]
    assert gh.writes[1] == [
        "gh",
        "issue",
        "close",
        "12",
        "--reason",
        "completed",
    ]


# --- repo parsing -------------------------------------------------------------


def test_owner_repo_added_to_every_call(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-progress")
    code, out, _ = run(
        capsys,
        "owner/repo#12",
        "--state",
        "in-review",
        "--comment",
        "hi",
        "--execute",
    )
    assert code == 0 and out["issue"] == "owner/repo#12"
    issue_calls = [c for c in gh.calls if c[1] != "auth"]
    assert [c[1:3] for c in issue_calls] == [
        ["issue", "view"],
        ["label", "list"],
        ["issue", "edit"],
        ["issue", "comment"],
    ]
    assert all(c[-2:] == ["--repo", "owner/repo"] for c in issue_calls)
    assert issue_calls[2][:4] == ["gh", "issue", "edit", "12"]


@pytest.mark.parametrize("ref", ["#12", "12"])
def test_plain_refs_have_no_repo(gh: FakeGh, capsys, ref) -> None:
    code, out, _ = run(capsys, ref, "--state", "in-progress", "--execute")
    assert code == 0 and out["issue"] == ref
    assert all("--repo" not in c for c in gh.calls)
    assert [
        "gh",
        "issue",
        "view",
        "12",
        "--json",
        "state,stateReason,labels",
    ] in gh.calls


# --- comments -----------------------------------------------------------------


def test_comment_file_byte_identical(gh: FakeGh, capsys, tmp_path) -> None:
    content = 'line one "quoted"\n`tick` ünï\r\nlast line\n'
    f = tmp_path / "c.md"
    f.write_bytes(content.encode("utf-8"))
    code, out, _ = run(
        capsys,
        "12",
        "--state",
        "in-progress",
        "--comment-file",
        str(f),
        "--execute",
    )
    assert code == 0 and out["comment"] == content
    assert gh.comment_bodies == [content.encode("utf-8")]
    call = gh.writes[-1]
    assert (
        call[:4] == ["gh", "issue", "comment", "12"]
        and call[4] == "--body-file"
    )
    assert not Path(call[5]).exists()  # temp file cleaned up


def test_done_comment_body(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-review")
    code, out, _ = run(
        capsys, "12", "--state", "done", "--pr", "X", "--comment", "hi"
    )
    assert code == 0 and out["comment"] == "hi\n\nMerged: X"
    assert out["execute"] is False


def test_done_without_comment_has_merged_line(gh: FakeGh, capsys) -> None:
    """Done without a comment posts exactly the Merged line."""
    run(capsys, "12", "--state", "done", "--pr", "abc123", "--execute")
    assert gh.comment_bodies == [b"Merged: abc123"]


def test_comment_without_state_change_still_posted(gh: FakeGh, capsys) -> None:
    code, out, _ = run(
        capsys, "12", "--state", "in-progress", "--comment", "go"
    )
    assert out["comment"] == "go"


# --- dry run ------------------------------------------------------------------


def test_dry_run_only_reads(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-progress")
    code, out, _ = run(capsys, "12", "--state", "in-review", "--comment", "x")
    assert code == 0 and out["execute"] is False and out["allowed"] is True
    assert gh.writes == []
    assert {tuple(c[1:3]) for c in gh.calls} <= {
        ("auth", "status"),
        ("issue", "view"),
        ("label", "list"),
    }


# --- write failures -----------------------------------------------------------


def test_edit_failure_reports_step(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-progress")
    gh.fail = {"issue edit"}
    code, out, err = run(
        capsys, "12", "--state", "in-review", "--comment", "x", "--execute"
    )
    assert code == 1 and out is not None
    assert "edit" in err and "not applied" in err
    assert [c[2] for c in gh.writes] == ["edit"]


def test_comment_failure_reports_state_applied(gh: FakeGh, capsys) -> None:
    gh.fail = {"issue comment"}
    code, _, err = run(
        capsys, "12", "--state", "in-progress", "--comment", "x", "--execute"
    )
    assert code == 1 and "comment" in err and "state change applied" in err


def test_close_failure_after_edit_is_partial(gh: FakeGh, capsys) -> None:
    gh.issue = open_issue("in-progress")
    gh.fail = {"issue close"}
    code, _, err = run(capsys, "12", "--state", "obsolete", "--execute")
    assert code == 1 and "close" in err and "partially applied" in err


def test_close_failure_after_reopen_says_left_reopened(
    gh: FakeGh, capsys
) -> None:
    """A failed close after a reopen says the issue was left reopened."""
    gh.issue = closed_issue()
    gh.fail = {"issue close"}
    code, _, err = run(
        capsys, "12", "--state", "obsolete", "--allow-backward", "--execute"
    )
    assert code == 1 and "close" in err and "left reopened" in err


def test_edit_failure_after_reopen_says_left_reopened(
    gh: FakeGh, capsys
) -> None:
    """A failed label edit after a reopen says the issue was left reopened."""
    gh.issue = {
        "state": "CLOSED",
        "stateReason": "COMPLETED",
        "labels": [{"name": "in-progress"}],
    }
    gh.fail = {"issue edit"}
    code, _, err = run(
        capsys, "12", "--state", "obsolete", "--allow-backward", "--execute"
    )
    assert code == 1 and "left reopened" in err
    assert [c[2] for c in gh.writes] == ["reopen", "edit"]


def test_reopen_failure_has_no_left_reopened_note(gh: FakeGh, capsys) -> None:
    """A failed reopen does not claim the issue was left reopened."""
    gh.issue = closed_issue()
    gh.fail = {"issue reopen"}
    code, _, err = run(
        capsys, "12", "--state", "obsolete", "--allow-backward", "--execute"
    )
    assert code == 1 and "left reopened" not in err


def test_reopen_failure_not_applied(gh: FakeGh, capsys) -> None:
    gh.issue = closed_issue()
    gh.fail = {"issue reopen"}
    code, _, err = run(
        capsys, "12", "--state", "backlog", "--allow-backward", "--execute"
    )
    assert code == 1 and "reopen" in err and "not applied" in err


def test_write_oserror_is_failure(gh: FakeGh, monkeypatch, capsys) -> None:
    def flaky(argv: list[str], **kw: Any) -> subprocess.CompletedProcess:
        if argv[1:3] == ["issue", "edit"]:
            raise OSError("gone")
        return gh(argv, **kw)

    monkeypatch.setattr(github_cli.subprocess, "run", flaky)
    gh.issue = open_issue("in-progress")
    code, _, err = run(capsys, "12", "--state", "in-review", "--execute")
    assert code == 1 and "not applied" in err
