"""Unit tests for linear_cli.py — no network, no LINEAR_API_KEY required."""

from __future__ import annotations

import io
import json
import sys
import urllib.error
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import linear_cli  # noqa: E402


class _FakeResp:
    def __init__(self, payload: dict):
        self._data = json.dumps(payload).encode()

    def read(self) -> bytes:
        return self._data

    def __enter__(self) -> "_FakeResp":
        return self

    def __exit__(self, *_exc) -> None:
        return None


class TestGraphqlTransport:
    def test_returns_data_on_success(self):
        with mock.patch.object(
            linear_cli.urllib.request, "urlopen", return_value=_FakeResp({"data": {"ok": 1}})
        ):
            assert linear_cli.graphql("k", "query {}") == {"ok": 1}

    def test_graphql_errors_raise_without_retry(self):
        payload = {"data": None, "errors": [{"message": "bad"}]}
        with mock.patch.object(
            linear_cli.urllib.request, "urlopen", return_value=_FakeResp(payload)
        ) as m:
            with pytest.raises(linear_cli.LinearCliError):
                linear_cli.graphql("k", "query {}")
        assert m.call_count == 1

    def test_4xx_fails_fast(self):
        err = urllib.error.HTTPError(
            linear_cli.GRAPHQL_URL, 400, "Bad Request", {}, io.BytesIO(b"nope")
        )
        with mock.patch.object(linear_cli.urllib.request, "urlopen", side_effect=err) as m:
            with pytest.raises(linear_cli.LinearCliError):
                linear_cli.graphql("k", "query {}")
        assert m.call_count == 1

    def test_5xx_is_retried_then_fails(self):
        err = urllib.error.HTTPError(linear_cli.GRAPHQL_URL, 503, "Unavailable", {}, None)
        with (
            mock.patch.object(linear_cli, "_sleep"),
            mock.patch.object(linear_cli.urllib.request, "urlopen", side_effect=err) as m,
        ):
            with pytest.raises(linear_cli.LinearCliError):
                linear_cli.graphql("k", "query {}")
        assert m.call_count == linear_cli._MAX_ATTEMPTS

    def test_transient_then_success(self):
        good = _FakeResp({"data": {"ok": 2}})
        err = urllib.error.URLError("temporary")
        with (
            mock.patch.object(linear_cli, "_sleep"),
            mock.patch.object(linear_cli.urllib.request, "urlopen", side_effect=[err, good]),
        ):
            assert linear_cli.graphql("k", "query {}") == {"ok": 2}


class TestVerbShape:
    def test_get_issue_projects_fields(self):
        issue = {
            "data": {
                "issue": {
                    "id": "uuid-1",
                    "identifier": "ABC-12",
                    "title": "T",
                    "description": "D",
                    "url": "https://linear.app/x",
                    "state": {"name": "In Progress", "type": "started"},
                    "labels": {"nodes": [{"name": "Chore"}, {"name": "Code Quality"}]},
                    "parent": {"identifier": "ABC-10", "title": "Epic"},
                    "team": {"id": "team-1"},
                }
            }
        }
        with mock.patch.object(
            linear_cli.urllib.request, "urlopen", return_value=_FakeResp(issue)
        ):
            out = linear_cli.cmd_get_issue("k", "ABC-12")
        assert out["identifier"] == "ABC-12"
        assert out["state"] == "In Progress"
        assert out["labels"] == ["Chore", "Code Quality"]
        assert out["parent"] == "ABC-10"

    def test_list_sub_issues_projects_children(self):
        payload = {
            "data": {
                "issue": {
                    "children": {
                        "nodes": [
                            {
                                "identifier": "ABC-13",
                                "title": "Child",
                                "state": {"name": "Backlog"},
                            }
                        ]
                    }
                }
            }
        }
        with mock.patch.object(
            linear_cli.urllib.request, "urlopen", return_value=_FakeResp(payload)
        ):
            out = linear_cli.cmd_list_sub_issues("k", "ABC-12")
        assert out == [{"identifier": "ABC-13", "title": "Child", "state": "Backlog"}]

    def test_set_state_resolves_state_id_case_insensitively(self):
        responses = [
            _FakeResp(
                {
                    "data": {
                        "issue": {
                            "id": "uuid-1",
                            "identifier": "ABC-12",
                            "title": "T",
                            "description": "",
                            "url": "u",
                            "state": {"name": "Backlog", "type": "backlog"},
                            "labels": {"nodes": []},
                            "parent": None,
                            "team": {"id": "team-1"},
                        }
                    }
                }
            ),
            _FakeResp(
                {
                    "data": {
                        "team": {
                            "states": {
                                "nodes": [
                                    {"id": "s-todo", "name": "Todo"},
                                    {"id": "s-prog", "name": "In Progress"},
                                ]
                            }
                        }
                    }
                }
            ),
            _FakeResp(
                {
                    "data": {
                        "issueUpdate": {
                            "success": True,
                            "issue": {"identifier": "ABC-12", "state": {"name": "In Progress"}},
                        }
                    }
                }
            ),
        ]
        with mock.patch.object(linear_cli.urllib.request, "urlopen", side_effect=responses):
            out = linear_cli.cmd_set_state("k", "ABC-12", "in progress")
        assert out == {"identifier": "ABC-12", "state": "In Progress"}


class TestCliEntrypoint:
    def test_missing_key_returns_exit_2(self):
        with mock.patch.dict(linear_cli.os.environ, {"LINEAR_API_KEY": ""}, clear=False):
            with mock.patch("sys.stderr", new=io.StringIO()):
                assert linear_cli.main(["get-issue", "ABC-12"]) == linear_cli.EXIT_NO_KEY

    def test_hard_failure_returns_exit_1(self):
        with mock.patch.dict(linear_cli.os.environ, {"LINEAR_API_KEY": "k"}, clear=False):
            with mock.patch.object(
                linear_cli, "cmd_get_issue", side_effect=linear_cli.LinearCliError("boom")
            ):
                with mock.patch("sys.stderr", new=io.StringIO()):
                    assert linear_cli.main(["get-issue", "ABC-12"]) == linear_cli.EXIT_HARD_FAILURE

    def test_success_prints_json_and_exit_0(self):
        with mock.patch.dict(linear_cli.os.environ, {"LINEAR_API_KEY": "k"}, clear=False):
            with mock.patch.object(
                linear_cli, "cmd_get_issue", return_value={"identifier": "ABC-12"}
            ):
                buf = io.StringIO()
                with mock.patch("sys.stdout", new=buf):
                    assert linear_cli.main(["get-issue", "ABC-12"]) == linear_cli.EXIT_OK
        assert json.loads(buf.getvalue())["identifier"] == "ABC-12"


# --- transition ---------------------------------------------------------------

_STATES = [
    {"id": "s-triage", "name": "Triage", "type": "triage"},
    {"id": "s-backlog", "name": "Backlog", "type": "backlog"},
    {"id": "s-prog", "name": "In Progress", "type": "started"},
    {"id": "s-rev", "name": "In Review", "type": "started"},
    {"id": "s-blocked", "name": "Blocked", "type": "started"},
    {"id": "s-done", "name": "Done", "type": "completed"},
    {"id": "s-canc", "name": "Canceled", "type": "canceled"},
]


class FakeLinear:
    """Fake urlopen: dispatches by GraphQL operation, records requests."""

    def __init__(
        self,
        state="Backlog",
        state_type="backlog",
        states=None,
        labels=(),
        team_labels=(),
        workspace_labels=(),
        other_team_labels=(),
        fail=None,
        missing=False,
    ):
        self.state, self.state_type = state, state_type
        self.states = _STATES if states is None else states
        self.labels = [{"id": f"il-{n}", "name": n} for n in labels]
        self.team_labels = [
            {"id": f"tl-{n}", "name": n, "team": {"id": "team-1"}}
            for n in team_labels
        ]
        self.workspace_labels = [
            {"id": f"wl-{n}", "name": n, "team": None}
            for n in workspace_labels
        ]
        self.other_team_labels = [
            {"id": f"ot-{n}", "name": n, "team": {"id": "team-2"}}
            for n in other_team_labels
        ]
        self.fail = fail
        self.missing = missing
        self.requests: list[tuple[str, dict]] = []

    def __call__(self, req, timeout=None):
        """Answer one request like the Linear API would.

        Args:
            req: The urllib request.
            timeout: Ignored.

        Returns:
            A fake response carrying the GraphQL payload.
        """
        body = json.loads(req.data.decode())
        q, v = body["query"], body["variables"]
        self.requests.append((q, v))
        if "query Issue(" in q:
            issue = (
                None
                if self.missing
                else {
                    "id": "uuid-1",
                    "identifier": "CON-1",
                    "title": "T",
                    "description": "",
                    "url": "u",
                    "state": {
                        "id": "x",
                        "name": self.state,
                        "type": self.state_type,
                    },
                    "labels": {"nodes": self.labels},
                    "parent": None,
                    "team": {"id": "team-1"},
                }
            )
            data = {"issue": issue}
        elif "query TeamStates" in q:
            data = {"team": {"states": {"nodes": self.states}}}
        elif "query BlockedLabel" in q:
            want = v["name"].lower()
            nodes = [
                n
                for n in self.team_labels
                + self.workspace_labels
                + self.other_team_labels
                if n["name"].lower() == want
            ]
            data = {"issueLabels": {"nodes": nodes}}
        else:
            key = q.split("{")[1].split("(")[0].strip()
            data = {key: {"success": self.fail != key}}
        return _FakeResp({"data": data})

    def mutations(self) -> list[str]:
        """Return the names of the mutations sent, in order."""
        return [
            q.split("{")[1].split("(")[0].strip()
            for q, _ in self.requests
            if q.lstrip().startswith("mutation")
        ]

    def mutation_vars(self, name: str) -> dict:
        """Return the variables of the first mutation called `name`."""
        return next(
            v
            for q, v in self.requests
            if f"{name}(" in q and q.lstrip().startswith("mutation")
        )


def _run(fake, argv, capsys, key="k"):
    """Run `linear_cli.main(["transition", *argv])` against a fake API.

    Args:
        fake: The FakeLinear (or compatible urlopen stand-in).
        argv: Arguments after `transition`.
        capsys: The pytest capture fixture.
        key: Value for LINEAR_API_KEY.

    Returns:
        A (exit code, stdout, stderr) triple.
    """
    env = {"LINEAR_API_KEY": key}
    with (
        mock.patch.dict(linear_cli.os.environ, env, clear=False),
        mock.patch.object(
            linear_cli.urllib.request, "urlopen", side_effect=fake
        ),
    ):
        code = linear_cli.main(["transition", *argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def _plan(out: str) -> dict:
    """Parse the plan JSON printed on stdout."""
    return json.loads(out)


class TestTransitionArgErrors:
    @pytest.mark.parametrize(
        "argv",
        [
            ["CON-1", "--state", "nonsense"],
            ["CON-1"],
            ["--state", "done"],
            ["CON-1", "--state", "backlog", "--bogus"],
            [
                "CON-1",
                "--state",
                "backlog",
                "--comment",
                "a",
                "--comment-file",
                "x",
            ],
            [
                "CON-1",
                "--state",
                "backlog",
                "--comment-file",
                "/nonexistent/f.md",
            ],
            ["CON-1", "--state", "in-review", "--pr", "http://x"],
            ["CON-1", "--state", "done", "--pr", ""],
            ["CON-1", "--state", "done", "--pr", "  "],
            ["CON-1", "--state", "backlog", "--comment", ""],
            ["CON-1", "--state", "backlog", "--comment", " \n\t"],
            ["CON-1", "--state", "done", "--pr", "p", "--comment", ""],
        ],
    )
    def test_exit_1_no_json_no_network(self, argv, capsys):
        fake = FakeLinear()
        code, out, err = _run(fake, argv, capsys, key="")
        assert code == 1
        assert out == ""
        assert err
        assert fake.requests == []

    def test_arg_error_precedes_credentials(self, capsys):
        code, _, _ = _run(
            FakeLinear(), ["CON-1", "--state", "zzz"], capsys, key=""
        )
        assert code == 1

    def test_non_utf8_comment_file(self, tmp_path, capsys):
        f = tmp_path / "c.md"
        f.write_bytes(b"\xff\xfe\x00bad")
        argv = ["CON-1", "--state", "backlog", "--comment-file", str(f)]
        fake = FakeLinear()
        code, out, err = _run(fake, argv, capsys)
        assert code == 1 and out == ""
        assert "cannot read comment file" in err
        assert "Traceback" not in err
        assert fake.requests == []

    @pytest.mark.parametrize("content", [b"", b" \n\t\n"])
    def test_blank_comment_file(self, content, tmp_path, capsys):
        f = tmp_path / "c.md"
        f.write_bytes(content)
        fake = FakeLinear()
        for state in ("backlog", "in-progress"):
            argv = ["CON-1", "--state", state, "--comment-file", str(f)]
            code, out, err = _run(fake, argv, capsys, key="")
            assert code == 1 and out == ""
            assert "empty" in err
        assert fake.requests == []

    def test_help_still_exits_0(self):
        with pytest.raises(SystemExit) as exc:
            linear_cli.main(["transition", "--help"])
        assert exc.value.code == 0

    def test_existing_verbs_keep_argparse_exit_2(self):
        with mock.patch("sys.stderr", new=io.StringIO()):
            with pytest.raises(SystemExit) as exc:
                linear_cli.main(["get-issue"])
        assert exc.value.code == 2

    def test_main_parser_lists_transition(self):
        ns = linear_cli.build_parser().parse_args(
            ["transition", "CON-1", "--state", "done"]
        )
        assert ns.verb == "transition"


class TestTransitionCredentials:
    def test_missing_key_exit_2_no_json(self, capsys):
        fake = FakeLinear()
        code, out, err = _run(
            fake, ["CON-1", "--state", "in-progress"], capsys, key=""
        )
        assert code == 2 and out == "" and "LINEAR_API_KEY" in err
        assert fake.requests == []

    def test_issue_not_found_exit_1(self, capsys):
        code, out, err = _run(
            FakeLinear(missing=True),
            ["CON-1", "--state", "in-progress"],
            capsys,
        )
        assert code == 1 and out == "" and "not found" in err


class TestTransitionChecks:
    def test_same_state_noop(self, capsys):
        fake = FakeLinear(state="In Progress", state_type="started")
        argv = [
            "CON-1",
            "--state",
            "in-progress",
            "--execute",
            "--comment",
            "x",
        ]
        code, out, _ = _run(fake, argv, capsys)
        plan = _plan(out)
        assert code == 0
        assert plan["allowed"] is True and plan["reason"] == "already in state"
        assert (
            plan["comment"] is None
            and plan["from"] == plan["to"] == "in-progress"
        )
        assert fake.mutations() == []

    def test_done_requires_pr(self, capsys):
        fake = FakeLinear(state="In Review", state_type="started")
        code, out, _ = _run(
            fake, ["CON-1", "--state", "done", "--execute"], capsys
        )
        plan = _plan(out)
        assert (
            code == 1
            and plan["allowed"] is False
            and plan["reason"] == "done requires --pr"
        )
        assert plan["comment"] is None and fake.mutations() == []

    def test_done_with_pr_comment_body(self, capsys):
        fake = FakeLinear(state="In Review", state_type="started")
        argv = ["CON-1", "--state", "done", "--pr", "X", "--comment", "hi"]
        code, out, _ = _run(fake, argv, capsys)
        plan = _plan(out)
        assert code == 0 and plan["comment"] == "hi\n\nMerged: X"
        assert plan["mapped_status"] == "Done" and plan["from"] == "in-review"

    def test_done_with_pr_only_comment(self, capsys):
        fake = FakeLinear(state="In Review", state_type="started")
        argv = ["CON-1", "--state", "done", "--pr", "abc123", "--execute"]
        _, out, _ = _run(fake, argv, capsys)
        assert _plan(out)["comment"] == "Merged: abc123"
        body = fake.mutation_vars("commentCreate")["body"]
        assert body == "Merged: abc123"

    def test_done_with_comment_file_appends_merged(self, tmp_path, capsys):
        f = tmp_path / "c.md"
        f.write_bytes(b"line\n")
        fake = FakeLinear(state="In Review", state_type="started")
        argv = ["CON-1", "--state", "done", "--pr", "p", "--execute"]
        argv += ["--comment-file", str(f)]
        _, out, _ = _run(fake, argv, capsys)
        assert _plan(out)["comment"] == "line\n\n\nMerged: p"
        body = fake.mutation_vars("commentCreate")["body"]
        assert body == "line\n\n\nMerged: p"

    def test_backward_refused_then_allowed(self, capsys):
        fake = FakeLinear(state="In Review", state_type="started")
        code, out, _ = _run(
            fake, ["CON-1", "--state", "in-progress", "--execute"], capsys
        )
        plan = _plan(out)
        assert (
            code == 1
            and plan["reason"] == "backward transition"
            and plan["allowed"] is False
        )
        assert fake.mutations() == []
        fake = FakeLinear(state="In Review", state_type="started")
        code, out, _ = _run(
            fake,
            ["CON-1", "--state", "in-progress", "--allow-backward"],
            capsys,
        )
        assert code == 0 and _plan(out)["allowed"] is True

    def test_from_closed_is_backward(self, capsys):
        fake = FakeLinear(state="Done", state_type="completed")
        code, out, _ = _run(fake, ["CON-1", "--state", "in-progress"], capsys)
        assert code == 1 and _plan(out)["reason"] == "backward transition"

    def test_blocked_to_in_progress_allowed(self, capsys):
        fake = FakeLinear(state="Blocked", state_type="started")
        code, out, _ = _run(fake, ["CON-1", "--state", "in-progress"], capsys)
        plan = _plan(out)
        assert (
            code == 0 and plan["from"] == "blocked" and plan["allowed"] is True
        )

    def test_to_blocked_and_obsolete_not_backward(self, capsys):
        fake = FakeLinear(state="In Review", state_type="started")
        code, _, _ = _run(fake, ["CON-1", "--state", "blocked"], capsys)
        assert code == 0
        fake = FakeLinear(state="In Review", state_type="started")
        code, out, _ = _run(fake, ["CON-1", "--state", "obsolete"], capsys)
        assert code == 0 and _plan(out)["mapped_status"] == "Canceled"

    def test_unmapped_state_from_null_never_backward(self, capsys):
        fake = FakeLinear(state="Weird", state_type="started")
        code, out, _ = _run(fake, ["CON-1", "--state", "backlog"], capsys)
        plan = _plan(out)
        assert code == 0 and plan["from"] is None and plan["allowed"] is True

    def test_state_type_completed_is_done(self, capsys):
        fake = FakeLinear(state="Shipped", state_type="completed")
        _, out, _ = _run(
            fake, ["CON-1", "--state", "done", "--pr", "x"], capsys
        )
        plan = _plan(out)
        assert plan["from"] == "done" and plan["reason"] == "already in state"

    def test_state_type_canceled_is_obsolete(self, capsys):
        fake = FakeLinear(state="Duplicate", state_type="canceled")
        _, out, _ = _run(fake, ["CON-1", "--state", "obsolete"], capsys)
        assert _plan(out)["from"] == "obsolete"

    def test_missing_target_state_refused(self, capsys):
        states = [s for s in _STATES if s["name"] != "In Review"]
        fake = FakeLinear(
            state="In Progress", state_type="started", states=states
        )
        code, out, _ = _run(
            fake, ["CON-1", "--state", "in-review", "--execute"], capsys
        )
        plan = _plan(out)
        assert (
            code == 1
            and plan["allowed"] is False
            and "In Review" in plan["reason"]
        )
        assert fake.mutations() == []

    def test_check_order(self, capsys):
        fake = FakeLinear(state="Done", state_type="completed")
        code, _, _ = _run(
            fake, ["CON-1", "--state", "done", "--pr", "x"], capsys
        )
        assert code == 0  # check 3 before everything after it
        fake = FakeLinear(state="Done", state_type="completed", states=[])
        _, out, _ = _run(fake, ["CON-1", "--state", "backlog"], capsys)
        assert (
            _plan(out)["reason"] == "backward transition"
        )  # check 5 before check 6
        fake = FakeLinear(state="Done", state_type="completed")
        _, out, _ = _run(fake, ["CON-1", "--state", "obsolete"], capsys)
        assert _plan(out)["reason"] == "backward transition"
        fake = FakeLinear(state="In Review", state_type="started", states=[])
        _, out, _ = _run(fake, ["CON-1", "--state", "done"], capsys)
        assert (
            _plan(out)["reason"] == "done requires --pr"
        )  # check 4 before check 6


class TestTransitionOutputAndExecute:
    def test_dry_run_no_mutation(self, capsys):  # AC-4
        fake = FakeLinear(state="Backlog", state_type="backlog")
        code, out, _ = _run(fake, ["CON-1", "--state", "in-progress"], capsys)
        plan = _plan(out)
        assert (
            code == 0 and plan["execute"] is False and plan["allowed"] is True
        )
        assert plan == {
            "issue": "CON-1",
            "from": "backlog",
            "to": "in-progress",
            "mapped_status": "In Progress",
            "labels_add": [],
            "labels_remove": [],
            "comment": None,
            "execute": False,
            "allowed": True,
            "reason": "",
        }
        assert fake.mutations() == []

    def test_execute_state_then_comment_byte_identical(
        self, tmp_path, capsys
    ):  # AC-5
        content = 'line one\nsay "hi" and `code`\nlast line\n'
        f = tmp_path / "f.md"
        f.write_bytes(content.encode())
        fake = FakeLinear(state="Backlog", state_type="backlog")
        argv = [
            "CON-1",
            "--state",
            "in-progress",
            "--execute",
            "--comment-file",
            str(f),
        ]
        code, out, _ = _run(fake, argv, capsys)
        assert code == 0 and _plan(out)["execute"] is True
        assert fake.mutations() == ["issueUpdate", "commentCreate"]
        assert fake.mutation_vars("issueUpdate") == {
            "id": "uuid-1",
            "stateId": "s-prog",
        }
        assert (
            fake.mutation_vars("commentCreate")["body"].encode()
            == f.read_bytes()
        )

    def test_execute_without_comment_only_state(self, capsys):
        fake = FakeLinear()
        _run(fake, ["CON-1", "--state", "in-progress", "--execute"], capsys)
        assert fake.mutations() == ["issueUpdate"]

    def test_json_printed_before_writes(self, capsys):
        fake = FakeLinear()
        printed_at: list[int] = []
        real = linear_cli.json.dumps

        def spy(obj, *a, **k):
            if isinstance(obj, dict) and "allowed" in obj:
                printed_at.append(len(fake.mutations()))
            return real(obj, *a, **k)

        with mock.patch.object(linear_cli.json, "dumps", side_effect=spy):
            _run(fake, ["CON-1", "--state", "in-progress", "--execute"], capsys)
        assert printed_at == [0]

    def test_state_failure_reports_not_applied(self, capsys):
        fake = FakeLinear(fail="issueUpdate")
        argv = [
            "CON-1",
            "--state",
            "in-progress",
            "--execute",
            "--comment",
            "c",
        ]
        code, out, err = _run(fake, argv, capsys)
        assert code == 1 and "state change" in err and "NOT applied" in err
        assert fake.mutations() == ["issueUpdate"]
        assert json.loads(out)["allowed"] is True

    def test_comment_failure_reports_state_applied(self, capsys):
        fake = FakeLinear(fail="commentCreate")
        argv = [
            "CON-1",
            "--state",
            "in-progress",
            "--execute",
            "--comment",
            "c",
        ]
        code, _, err = _run(fake, argv, capsys)
        assert (
            code == 1 and "comment" in err and "state change was applied" in err
        )
        assert fake.mutations() == ["issueUpdate", "commentCreate"]

    def test_write_http_error_reports_step(self, capsys):
        fake = FakeLinear()
        err400 = urllib.error.HTTPError(
            linear_cli.GRAPHQL_URL, 400, "Bad", {}, io.BytesIO(b"no")
        )

        def flaky(req, timeout=None):
            if (
                json.loads(req.data.decode())["query"]
                .lstrip()
                .startswith("mutation")
            ):
                raise err400
            return fake(req, timeout)

        code, _, err = _run(
            flaky, ["CON-1", "--state", "in-progress", "--execute"], capsys
        )
        assert code == 1 and "state change" in err and "NOT applied" in err


class TestTransitionLabelMode:
    @staticmethod
    def _states():
        return [s for s in _STATES if s["name"] != "Blocked"]

    def test_workspace_label_enables_label_mode(self, capsys):
        fake = FakeLinear(
            state="In Progress",
            state_type="started",
            states=self._states(),
            workspace_labels=["Blocked"],
        )
        code, out, _ = _run(
            fake, ["CON-1", "--state", "blocked", "--execute"], capsys
        )
        plan = _plan(out)
        assert code == 0 and plan["labels_add"] == ["Blocked"]
        assert fake.mutation_vars("issueAddLabel")["labelId"] == "wl-Blocked"

    def test_workspace_label_from_and_leave(self, capsys):
        fake = FakeLinear(
            state="In Progress",
            state_type="started",
            states=self._states(),
            labels=["Blocked"],
            workspace_labels=["Blocked"],
        )
        argv = ["CON-1", "--state", "in-review", "--execute"]
        code, out, _ = _run(fake, argv, capsys)
        plan = _plan(out)
        assert code == 0 and plan["from"] == "blocked"
        assert plan["labels_remove"] == ["Blocked"]
        assert fake.mutations() == ["issueUpdate", "issueRemoveLabel"]

    def test_team_label_preferred_over_workspace(self, capsys):
        fake = FakeLinear(
            state="In Progress",
            state_type="started",
            states=self._states(),
            team_labels=["Blocked"],
            workspace_labels=["Blocked"],
        )
        _run(fake, ["CON-1", "--state", "blocked", "--execute"], capsys)
        assert fake.mutation_vars("issueAddLabel")["labelId"] == "tl-Blocked"

    def test_other_team_label_ignored(self, capsys):
        fake = FakeLinear(
            state="In Progress",
            state_type="started",
            states=self._states(),
            other_team_labels=["Blocked"],
        )
        code, out, _ = _run(
            fake, ["CON-1", "--state", "blocked", "--execute"], capsys
        )
        plan = _plan(out)
        assert code == 1 and plan["allowed"] is False
        assert fake.mutations() == []

    def test_label_lookup_is_top_level_query(self, capsys):
        fake = FakeLinear(
            state="In Progress",
            state_type="started",
            states=self._states(),
            workspace_labels=["Blocked"],
        )
        _run(fake, ["CON-1", "--state", "blocked"], capsys)
        queries = [q for q, _ in fake.requests if "BlockedLabel" in q]
        assert len(queries) == 1
        assert "issueLabels(" in queries[0] and "eqIgnoreCase" in queries[0]
        assert "first: 250" in queries[0]
        states_q = next(q for q, _ in fake.requests if "TeamStates" in q)
        assert "first: 250" in states_q

    def test_blocked_noop_reports_current_state_name(self, capsys):
        fake = FakeLinear(
            state="In Progress",
            state_type="started",
            states=self._states(),
            labels=["Blocked"],
            team_labels=["Blocked"],
        )
        code, out, _ = _run(fake, ["CON-1", "--state", "blocked"], capsys)
        plan = _plan(out)
        assert code == 0 and plan["reason"] == "already in state"
        assert plan["mapped_status"] == "In Progress"

    def test_blocked_refusal_reports_current_state_name(self, capsys):
        fake = FakeLinear(
            state="Done",
            state_type="completed",
            states=self._states(),
            team_labels=["Blocked"],
        )
        _, out, _ = _run(fake, ["CON-1", "--state", "blocked"], capsys)
        plan = _plan(out)
        assert plan["reason"] == "backward transition"
        assert plan["mapped_status"] == "Done"

    def test_to_blocked_adds_label_no_state_change(self, capsys):
        fake = FakeLinear(
            state="In Progress",
            state_type="started",
            states=self._states(),
            team_labels=["Blocked"],
        )
        argv = ["CON-1", "--state", "blocked", "--execute", "--comment", "why"]
        code, out, _ = _run(fake, argv, capsys)
        plan = _plan(out)
        assert code == 0
        assert plan["labels_add"] == ["Blocked"] and plan["labels_remove"] == []
        assert plan["mapped_status"] == "In Progress"
        assert fake.mutations() == ["issueAddLabel", "commentCreate"]
        assert fake.mutation_vars("issueAddLabel") == {
            "id": "uuid-1",
            "labelId": "tl-Blocked",
        }

    def test_from_blocked_removes_label_and_sets_state(self, capsys):
        fake = FakeLinear(
            state="In Review",
            state_type="started",
            states=self._states(),
            labels=["blocked"],
            team_labels=["blocked"],
        )
        code, out, _ = _run(
            fake, ["CON-1", "--state", "in-progress", "--execute"], capsys
        )
        plan = _plan(out)
        assert code == 0 and plan["from"] == "blocked"
        assert plan["labels_remove"] == ["blocked"] and plan["labels_add"] == []
        assert plan["mapped_status"] == "In Progress"
        assert fake.mutations() == ["issueUpdate", "issueRemoveLabel"]
        assert fake.mutation_vars("issueRemoveLabel")["labelId"] == "il-blocked"

    def test_from_blocked_same_workflow_state_only_label(self, capsys):
        fake = FakeLinear(
            state="In Progress",
            state_type="started",
            states=self._states(),
            labels=["Blocked"],
            team_labels=["Blocked"],
        )
        code, out, _ = _run(
            fake, ["CON-1", "--state", "in-progress", "--execute"], capsys
        )
        assert code == 0 and _plan(out)["from"] == "blocked"
        assert fake.mutations() == ["issueRemoveLabel"]

    def test_done_removes_label_if_present(self, capsys):
        fake = FakeLinear(
            state="In Review",
            state_type="started",
            states=self._states(),
            labels=["Blocked"],
            team_labels=["Blocked"],
        )
        argv = ["CON-1", "--state", "done", "--pr", "p", "--execute"]
        code, out, _ = _run(fake, argv, capsys)
        plan = _plan(out)
        assert code == 0 and plan["labels_remove"] == ["Blocked"]
        assert fake.mutations() == [
            "issueUpdate",
            "issueRemoveLabel",
            "commentCreate",
        ]

    def test_done_without_label_has_empty_lists(self, capsys):
        fake = FakeLinear(
            state="In Review",
            state_type="started",
            states=self._states(),
            team_labels=["Blocked"],
        )
        _, out, _ = _run(
            fake, ["CON-1", "--state", "done", "--pr", "p"], capsys
        )
        plan = _plan(out)
        assert plan["labels_remove"] == [] and plan["labels_add"] == []

    def test_neither_state_nor_label_refused(self, capsys):
        fake = FakeLinear(
            state="In Progress", state_type="started", states=self._states()
        )
        code, out, _ = _run(
            fake, ["CON-1", "--state", "blocked", "--execute"], capsys
        )
        plan = _plan(out)
        assert (
            code == 1
            and plan["allowed"] is False
            and "Blocked" in plan["reason"]
        )
        assert fake.mutations() == []

    def test_blocked_state_wins_over_label(self, capsys):
        fake = FakeLinear(
            state="In Progress",
            state_type="started",
            labels=["Blocked"],
            team_labels=["Blocked"],
        )
        _, out, _ = _run(fake, ["CON-1", "--state", "blocked"], capsys)
        plan = _plan(out)
        assert plan["from"] == "in-progress" and plan["labels_add"] == []
        assert plan["mapped_status"] == "Blocked"

    def test_closed_issue_with_label_is_not_blocked(self, capsys):
        fake = FakeLinear(
            state="Done",
            state_type="completed",
            states=self._states(),
            labels=["Blocked"],
            team_labels=["Blocked"],
        )
        _, out, _ = _run(
            fake, ["CON-1", "--state", "done", "--pr", "x"], capsys
        )
        assert _plan(out)["from"] == "done"

    @pytest.mark.parametrize(
        "name,stype,current",
        [("Done", "completed", "done"), ("Canceled", "canceled", "obsolete")],
    )
    def test_closed_to_blocked_refused_with_allow_backward(
        self, capsys, name, stype, current
    ):
        fake = FakeLinear(
            state=name,
            state_type=stype,
            states=self._states(),
            team_labels=["Blocked"],
        )
        argv = [
            "CON-1",
            "--state",
            "blocked",
            "--allow-backward",
            "--execute",
            "--comment",
            "x",
        ]
        code, out, _ = _run(fake, argv, capsys)
        plan = _plan(out)
        assert code == 1 and plan["allowed"] is False
        assert plan["from"] == current
        assert plan["reason"] == (
            "cannot block a closed issue in label mode; "
            "move it to in-progress first"
        )
        assert plan["labels_add"] == [] and plan["labels_remove"] == []
        assert plan["comment"] is None
        assert fake.mutations() == []

    @pytest.mark.parametrize(
        "name,stype", [("Done", "completed"), ("Canceled", "canceled")]
    )
    def test_closed_to_blocked_without_allow_backward_still_backward(
        self, capsys, name, stype
    ):
        fake = FakeLinear(
            state=name,
            state_type=stype,
            states=self._states(),
            team_labels=["Blocked"],
        )
        code, out, _ = _run(fake, ["CON-1", "--state", "blocked"], capsys)
        plan = _plan(out)
        assert code == 1 and plan["reason"] == "backward transition"
        assert fake.mutations() == []

    def test_closed_to_blocked_with_blocked_state_unaffected(self, capsys):
        fake = FakeLinear(state="Done", state_type="completed")
        argv = ["CON-1", "--state", "blocked", "--allow-backward"]
        code, out, _ = _run(fake, argv, capsys)
        assert code == 0 and _plan(out)["allowed"] is True

    def test_label_failure_reports_step(self, capsys):
        fake = FakeLinear(
            state="In Progress",
            state_type="started",
            states=self._states(),
            team_labels=["Blocked"],
            fail="issueAddLabel",
        )
        code, _, err = _run(
            fake, ["CON-1", "--state", "blocked", "--execute"], capsys
        )
        assert code == 1 and "label change" in err and "NOT applied" in err


class TestGetIssueUnchangedByQueryExtension:
    def test_label_ids_not_exposed(self):
        issue = {
            "data": {
                "issue": {
                    "id": "u",
                    "identifier": "ABC-1",
                    "title": "T",
                    "description": None,
                    "url": "u",
                    "state": {"id": "s", "name": "Backlog", "type": "backlog"},
                    "labels": {"nodes": [{"id": "l1", "name": "Chore"}]},
                    "parent": None,
                    "team": {"id": "t"},
                }
            }
        }
        with mock.patch.object(
            linear_cli.urllib.request, "urlopen", return_value=_FakeResp(issue)
        ):
            out = linear_cli.cmd_get_issue("k", "ABC-1")
        assert out == {
            "identifier": "ABC-1",
            "title": "T",
            "description": "",
            "state": "Backlog",
            "state_type": "backlog",
            "labels": ["Chore"],
            "parent": None,
            "url": "u",
        }
