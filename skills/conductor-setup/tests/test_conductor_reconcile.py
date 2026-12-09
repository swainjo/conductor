"""Tests for the read-only drift reconciler (spec FR-4, AC-8)."""

from __future__ import annotations

import datetime as dt
import http.client
import io
import json
import subprocess
import sys
import urllib.error
from pathlib import Path
from typing import Any, Optional

import pytest

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "assets" / "scripts")
)
import conductor_reconcile as cr  # noqa: E402

NOW = dt.datetime(2026, 12, 5, 12, 0, tzinfo=dt.timezone.utc)
TEAM = "0287dc16-bbff-4d18-96dd-b5587fcdff9b"


def linear_md(policy: Optional[str] = None, team: bool = True) -> str:
    rows = ["| Field | Value |", "|-------|-------|"]
    if team:
        rows.append(f"| **Team id** | `{TEAM}` |")
    rows.append("| **Issue prefix** | `CON-` |")
    if policy is not None:
        rows.append(f"| **Done policy** | `{policy}` |")
    return "# Linear workspace\n\n" + "\n".join(rows) + "\n"


def github_md(policy: Optional[str] = None) -> str:
    rows = ["| Field | Value |", "|-------|-------|", "| **Owner** | `o` |"]
    if policy is not None:
        rows.append(f"| **Done policy** | {policy} |")
    return "# GitHub workspace\n\n" + "\n".join(rows) + "\n"


def make_ws(
    tmp_path: Path,
    backend: Optional[str] = "linear",
    policy: Optional[str] = None,
    tracks: Optional[dict] = None,
    archive: Optional[dict] = None,
) -> Path:
    """Build a workspace; tracks map dirname -> (metadata, plan)."""
    conductor = tmp_path / "conductor"
    conductor.mkdir()
    if backend == "linear":
        (conductor / "linear.md").write_text(linear_md(policy))
    elif backend == "github":
        (conductor / "github.md").write_text(github_md(policy))
    for sub, group in (("tracks", tracks or {}), ("archive", archive or {})):
        for name, (meta, plan) in group.items():
            d = conductor / sub / name
            d.mkdir(parents=True)
            if meta is not None:
                (d / "metadata.json").write_text(json.dumps(meta))
            if plan is not None:
                (d / "plan.md").write_text(plan)
    return tmp_path


def lin(
    ident: str,
    state: str = "In Progress",
    stype: str = "started",
    updated: str = "2026-12-04T00:00:00Z",
    labels: Optional[list] = None,
    title: Optional[str] = None,
    children: Optional[list] = None,
) -> dict:
    node = {
        "identifier": ident,
        "title": title or f"Title {ident}",
        "url": f"https://linear.app/x/issue/{ident}",
        "updatedAt": updated,
        "state": {"name": state, "type": stype},
        "labels": {"nodes": [{"name": n} for n in (labels or [])]},
    }
    if children is not None:
        node["children"] = {"nodes": [{"id": c} for c in children]}
    return node


def pr(
    number: int,
    title: str,
    branch: str = "main-x",
    body: str = "",
    merged: str = "2026-12-01T00:00:00Z",
) -> dict:
    return {
        "number": number,
        "title": title,
        "body": body,
        "headRefName": branch,
        "mergedAt": merged,
        "url": f"https://github.com/o/r/pull/{number}",
    }


class Env:
    """Mocked network + gh; records every request."""

    def __init__(self) -> None:
        self.open_issues: list[dict] = []
        self.lookups: dict[str, dict] = {}
        self.gql_bodies: list[str] = []
        self.prs: list[dict] = []
        self.gh_issues: list[dict] = []
        self.gh_views: dict[str, dict] = {}
        self.gh_missing = False
        self.gh_fail = False
        self.gh_calls: list[list[str]] = []
        self.gh_cwd: list[Any] = []

    # urllib
    def urlopen(self, req, timeout=None):
        body = json.loads(req.data.decode())
        self.gql_bodies.append(req.data.decode())
        query = body["query"]
        if "issues(" in query:
            data: dict = {"issues": {"nodes": self.open_issues}}
            out = {"data": data}
        else:
            node = self.lookups.get(body["variables"]["id"])
            if node is None:
                out = {"errors": [{"message": "Entity not found: Issue"}]}
            else:
                out = {"data": {"issue": node}}
        return _Resp(json.dumps(out))

    # subprocess
    def run(self, argv, **kwargs):
        self.gh_calls.append(list(argv))
        self.gh_cwd.append(kwargs.get("cwd"))
        if self.gh_missing:
            raise FileNotFoundError("gh")
        if self.gh_fail:
            return subprocess.CompletedProcess(argv, 1, "", "not logged in")
        sub = argv[1:3]
        if sub == ["pr", "list"]:
            out: Any = self.prs
        elif sub == ["issue", "list"]:
            out = self.gh_issues
        elif sub == ["issue", "view"]:
            view = self.gh_views.get(argv[3])
            if view is None:
                return subprocess.CompletedProcess(
                    argv,
                    1,
                    "",
                    "GraphQL: Could not resolve to an issue or pull "
                    "request with the number of 9.",
                )
            out = view
        else:  # pragma: no cover - would be a read-only violation
            raise AssertionError(f"forbidden gh call: {argv}")
        return subprocess.CompletedProcess(argv, 0, json.dumps(out), "")


class _Resp:
    def __init__(self, text: str) -> None:
        self._text = text

    def read(self) -> bytes:
        return self._text.encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def env(monkeypatch):
    e = Env()
    monkeypatch.setattr(cr.urllib.request, "urlopen", e.urlopen)
    monkeypatch.setattr(cr.subprocess, "run", e.run)
    monkeypatch.setattr(cr, "_now", lambda: NOW)
    monkeypatch.setattr(cr, "_sleep", lambda s: None)
    monkeypatch.setenv("LINEAR_API_KEY", "lin_test")
    return e


def run_main(ws: Path, capsys, *extra: str):
    code = cr.main(["--workspace", str(ws), *extra])
    out = capsys.readouterr()
    return code, out.out, out.err


def report(ws: Path, capsys, *extra: str) -> dict:
    code, out, err = run_main(ws, capsys, *extra)
    assert code == 0, err
    return json.loads(out)


def ids(items: list) -> list:
    return [i["id"] for i in items]


def track(issue: str, plan: Optional[str], name: Optional[str] = None):
    name = name or f"t-{issue.lower().strip('#')}"
    return name, ({"track_id": name, "linear": issue}, plan)


# ---------------------------------------------------------------- AC-8 (a)-(l)


def test_a_init_pr_only_is_merged_but_active(tmp_path, env, capsys):
    env.open_issues = [lin("CON-12")]
    env.prs = [
        pr(1, "chore(conductor): initialize track 'x'", branch="con-12-x")
    ]
    n, t = track("CON-12", "- [x] done\n")
    ws = make_ws(tmp_path, tracks={n: t})
    r = report(ws, capsys)
    assert r["reconcile_candidates"] == []
    assert r["merged_but_active"][0]["id"] == "CON-12"
    assert r["merged_but_active"][0]["why"] == "init_pr_only"
    assert "command" not in r["merged_but_active"][0]


def test_b_merged_feature_pr_and_closeout_open_is_candidate(
    tmp_path, env, capsys
):
    env.open_issues = [lin("CON-12", title="Feature")]
    env.prs = [pr(7, "feat: do it (CON-12)")]
    plan = "- [x] a\n  - [x] b\n- [ ] Mark **CON-12** Done in Linear\n"
    n, t = track("CON-12", plan)
    ws = make_ws(tmp_path, tracks={n: t})
    r = report(ws, capsys)
    c = r["reconcile_candidates"]
    assert len(c) == 1
    assert c[0]["id"] == "CON-12" and c[0]["track_id"] == n
    assert c[0]["pr_url"] == "https://github.com/o/r/pull/7"
    assert c[0]["command"] == (
        "python3 scripts/linear_cli.py transition CON-12 --state done "
        "--pr https://github.com/o/r/pull/7 --execute"
    )
    assert r["merged_but_active"] == []


def test_c_tilde_task_blocks_candidate(tmp_path, env, capsys):
    env.open_issues = [lin("CON-12")]
    env.prs = [pr(7, "feat: CON-12")]
    n, t = track("CON-12", "- [x] a\n- [~] half done\n")
    ws = make_ws(tmp_path, tracks={n: t})
    r = report(ws, capsys)
    assert r["reconcile_candidates"] == []
    assert r["merged_but_active"][0]["why"] == "open_plan_tasks"


def test_d_con12_does_not_match_con1(tmp_path, env, capsys):
    env.open_issues = [lin("CON-1")]
    env.prs = [pr(7, "feat: CON-12 something")]
    ws = make_ws(tmp_path)
    r = report(ws, capsys)
    assert r["reconcile_candidates"] == [] and r["merged_but_active"] == []


def test_e_done_issue_with_open_task(tmp_path, env, capsys):
    env.lookups["CON-5"] = lin("CON-5", "Done", "completed")
    n, t = track("CON-5", "- [x] a\n- [ ] left over\n")
    ws = make_ws(tmp_path, tracks={n: t})
    r = report(ws, capsys)
    assert ids(r["done_with_open_plan"]) == ["CON-5"]
    assert r["track_without_issue"] == []


def test_e_obsolete_issue_not_reported(tmp_path, env, capsys):
    env.lookups["CON-5"] = lin("CON-5", "Canceled", "canceled")
    n, t = track("CON-5", "- [ ] left over\n")
    r = report(make_ws(tmp_path, tracks={n: t}), capsys)
    assert r["done_with_open_plan"] == []


def test_e_done_with_only_closeout_open_not_reported(tmp_path, env, capsys):
    env.lookups["CON-5"] = lin("CON-5", "Done", "completed")
    n, t = track("CON-5", "- [x] a\n- [ ] Close CON-5 in Linear\n")
    r = report(make_ws(tmp_path, tracks={n: t}), capsys)
    assert r["done_with_open_plan"] == []


def test_f_stale_in_progress(tmp_path, env, capsys):
    env.open_issues = [
        lin("CON-2", updated="2026-11-15T12:00:00Z"),
        lin("CON-3", updated="2026-12-01T12:00:00Z"),
    ]
    n2, t2 = track("CON-2", "- [ ] x\n")
    n3, t3 = track("CON-3", "- [ ] x\n")
    ws = make_ws(tmp_path, tracks={n2: t2, n3: t3})
    r = report(ws, capsys)
    assert ids(r["stale_in_progress"]) == ["CON-2"]
    r = report(ws, capsys, "--stale-days", "30")
    assert r["stale_in_progress"] == []


def test_g_in_progress_without_track(tmp_path, env, capsys):
    env.open_issues = [lin("CON-2"), lin("CON-3", "In Review")]
    r = report(make_ws(tmp_path), capsys)
    assert ids(r["in_progress_without_track"]) == ["CON-2", "CON-3"]
    assert r["in_progress"][0]["track_id"] is None


def test_h_track_without_id(tmp_path, env, capsys):
    ws = make_ws(tmp_path, tracks={"noid": ({"track_id": "noid"}, "- [ ] x\n")})
    r = report(ws, capsys)
    assert r["track_without_issue"] == [{"track_id": "noid", "issue_id": None}]


def test_h_track_whose_issue_not_found(tmp_path, env, capsys):
    n, t = track("CON-99", "- [ ] x\n")
    r = report(make_ws(tmp_path, tracks={n: t}), capsys)
    assert r["track_without_issue"] == [{"track_id": n, "issue_id": "CON-99"}]


def test_i_both_tracker_files_exit_1(tmp_path, env, capsys):
    ws = make_ws(tmp_path)
    (ws / "conductor" / "github.md").write_text(github_md())
    code, out, err = run_main(ws, capsys)
    assert code == 1 and out == "" and "both" in err


def test_i_neither_tracker_file(tmp_path, env, capsys):
    ws = make_ws(tmp_path, backend=None)
    code, out, _ = run_main(ws, capsys)
    assert code == 0 and out.strip() == '{"backend": null}'
    assert env.gql_bodies == [] and env.gh_calls == []


def test_j_linear_gh_missing(tmp_path, env, capsys):
    env.gh_missing = True
    env.open_issues = [lin("CON-12")]
    env.prs = [pr(7, "feat: CON-12")]
    r = report(make_ws(tmp_path), capsys)
    assert r["prs_available"] is False
    assert r["reconcile_candidates"] == [] and r["merged_but_active"] == []
    assert ids(r["in_progress"]) == ["CON-12"]


def test_j_linear_gh_unauthenticated(tmp_path, env, capsys):
    env.gh_fail = True
    r = report(make_ws(tmp_path), capsys)
    assert r["prs_available"] is False


def test_k_annotated_sub_issue(tmp_path, env, capsys):
    env.open_issues = [lin("CON-13")]
    plan = (
        "# Plan\n\n## Phase 1 (CON-13)\n- [x] a\n\n"
        "## Phase 2\n- [ ] other work\n"
    )
    ws = make_ws(
        tmp_path,
        tracks={"epic": ({"track_id": "epic", "linear": "CON-9"}, plan)},
    )
    env.lookups["CON-9"] = lin("CON-9", "In Progress")
    r = report(ws, capsys)
    assert r["in_progress"][0]["track_id"] == "epic"
    assert r["in_progress_without_track"] == []


def test_k_annotated_scope_limits_open_tasks(tmp_path, env, capsys):
    env.open_issues = [lin("CON-13")]
    env.prs = [pr(7, "feat: CON-13")]
    plan = (
        "## Phase 1 (CON-13)\n- [x] a\n### sub\n- [x] b\n\n"
        "## Phase 2\n- [ ] other\n"
    )
    ws = make_ws(
        tmp_path,
        tracks={"epic": ({"track_id": "epic", "linear": "CON-9"}, plan)},
    )
    env.lookups["CON-9"] = lin("CON-9")
    r = report(ws, capsys)
    assert ids(r["reconcile_candidates"]) == ["CON-13"]


def test_k_annotated_scope_open_task_inside(tmp_path, env, capsys):
    env.open_issues = [lin("CON-13")]
    env.prs = [pr(7, "feat: CON-13")]
    plan = "## Phase 1 (CON-13)\n### sub\n- [ ] inside\n## Phase 2\n- [x] z\n"
    ws = make_ws(
        tmp_path,
        tracks={"epic": ({"track_id": "epic", "linear": "CON-9"}, plan)},
    )
    env.lookups["CON-9"] = lin("CON-9")
    r = report(ws, capsys)
    assert r["merged_but_active"][0]["why"] == "open_plan_tasks"


def test_l_custom_completed_state_name(tmp_path, env, capsys):
    env.lookups["CON-5"] = lin("CON-5", "Shipped", "completed")
    n, t = track("CON-5", "- [ ] stray\n")
    r = report(make_ws(tmp_path, tracks={n: t}), capsys)
    assert ids(r["done_with_open_plan"]) == ["CON-5"]


# ------------------------------------------------------------- read-only proof


def test_read_only_requests(tmp_path, env, capsys):
    env.open_issues = [lin("CON-12")]
    env.lookups["CON-5"] = lin("CON-5", "Done", "completed")
    env.prs = [pr(7, "feat: CON-12")]
    n, t = track("CON-5", "- [ ] x\n")
    ws = make_ws(tmp_path, tracks={n: t})
    before = sorted(str(p) for p in ws.rglob("*"))
    contents = {p: p.read_text() for p in ws.rglob("*") if p.is_file()}
    report(ws, capsys)
    assert env.gql_bodies
    assert all("mutation" not in b for b in env.gql_bodies)
    assert env.gh_calls
    for argv in env.gh_calls:
        assert argv[0] == "gh"
        assert argv[1:3] in (
            ["pr", "list"],
            ["issue", "list"],
            ["issue", "view"],
        )
    assert sorted(str(p) for p in ws.rglob("*")) == before
    assert {p: p.read_text() for p in ws.rglob("*") if p.is_file()} == contents


def test_gh_runs_in_workspace(tmp_path, env, capsys):
    env.open_issues = []
    report(make_ws(tmp_path), capsys)
    assert env.gh_cwd and all(c == str(tmp_path) for c in env.gh_cwd)


# ----------------------------------------------------------------- Done policy


def test_done_policy_missing_row_is_explicit(tmp_path, env, capsys):
    assert report(make_ws(tmp_path), capsys)["done_policy"] == "explicit"


def test_done_policy_on_merge(tmp_path, env, capsys):
    ws = make_ws(tmp_path, policy="on-merge")
    assert report(ws, capsys)["done_policy"] == "on-merge"


def test_done_policy_case_and_decoration(tmp_path, env, capsys):
    ws = make_ws(tmp_path, policy="On-Merge")
    assert report(ws, capsys)["done_policy"] == "on-merge"


def test_done_policy_invalid_exit_1(tmp_path, env, capsys):
    code, out, err = run_main(make_ws(tmp_path, policy="always"), capsys)
    assert code == 1 and out == "" and "Done policy" in err


def test_linear_missing_team_id_exit_1(tmp_path, env, capsys):
    ws = make_ws(tmp_path)
    (ws / "conductor" / "linear.md").write_text(linear_md(team=False))
    assert run_main(ws, capsys)[0] == 1


def test_team_id_sent_to_linear(tmp_path, env, capsys):
    report(make_ws(tmp_path), capsys)
    assert json.loads(env.gql_bodies[0])["variables"]["team"] == TEAM


# ------------------------------------------------------------ matching helpers


def test_branch_segment_matching():
    p = lambda b: {"title": "x", "body": "", "headRefName": b}  # noqa: E731
    assert cr.pr_references("linear", "CON-12", p("feature/con-12-slug"))
    assert cr.pr_references("linear", "CON-12", p("con-12"))
    assert not cr.pr_references("linear", "CON-12", p("con-123-x"))
    assert not cr.pr_references("linear", "CON-12", p("xcon-12-x"))
    assert cr.pr_references("github", "12", p("12-fix-it"))
    assert cr.pr_references("github", "12", p("fix/12-it"))
    assert not cr.pr_references("github", "12", p("123-fix"))


def test_title_and_body_matching_linear():
    base = {"headRefName": "x"}
    assert cr.pr_references(
        "linear", "CON-12", {**base, "title": "con-12: x", "body": ""}
    )
    assert cr.pr_references(
        "linear", "CON-12", {**base, "title": "x", "body": "Closes CON-12."}
    )
    assert not cr.pr_references(
        "linear", "CON-12", {**base, "title": "CON-123", "body": None}
    )
    assert not cr.pr_references(
        "linear", "CON-12", {**base, "title": "ACON-12", "body": ""}
    )


def test_github_hash_matching_rules():
    base = {"headRefName": "x"}
    ref = lambda t, b="": cr.pr_references(
        "github", "12", {**base, "title": t, "body": b}
    )  # noqa: E731
    assert ref("fix (#12)")
    assert ref("x", "Closes #12")
    assert not ref("fix #123")
    assert not ref("see o/r#12")
    assert not ref("v1#12")
    assert not ref("x", "issue 12")


def test_normalise_ids():
    assert cr.normalise_id("github", "owner/repo#12") == "12"
    assert cr.normalise_id("github", "#12") == "12"
    assert cr.normalise_id("github", 12) == "12"
    assert cr.normalise_id("github", "abc") is None
    assert cr.normalise_id("linear", "con-3") == "CON-3"
    assert cr.normalise_id("linear", None) is None
    assert cr.normalise_id("linear", "") is None


# -------------------------------------------------------------------- misc


def test_truncated_flag(tmp_path, env, capsys):
    make_ws(tmp_path)
    env.open_issues = [lin(f"CON-{i}") for i in range(250)]
    assert report(tmp_path, capsys)["truncated"] is True
    env.open_issues = env.open_issues[:249]
    assert report(tmp_path, capsys)["truncated"] is False


def test_limit_only_affects_pr_list(tmp_path, env, capsys):
    report(make_ws(tmp_path), capsys, "--limit", "5")
    pr_call = next(c for c in env.gh_calls if c[1:3] == ["pr", "list"])
    assert pr_call[pr_call.index("--limit") + 1] == "5"
    assert "--state" in pr_call and "merged" in pr_call
    # Linear issue fetch uses the fixed 250, independent of --limit
    assert json.loads(env.gql_bodies[0])["variables"]["first"] == 250


def test_limit_does_not_change_github_issue_list(tmp_path, env, capsys):
    ws = make_ws(tmp_path, backend="github")
    report(ws, capsys, "--limit", "5")
    issue_call = next(c for c in env.gh_calls if c[1:3] == ["issue", "list"])
    assert issue_call[issue_call.index("--limit") + 1] == "250"


def test_missing_linear_api_key_exit_2(tmp_path, env, monkeypatch, capsys):
    monkeypatch.delenv("LINEAR_API_KEY")
    code, out, err = run_main(make_ws(tmp_path), capsys)
    assert code == 2 and out == "" and "LINEAR_API_KEY" in err


def test_linear_blocked_label_bucket(tmp_path, env, capsys):
    env.open_issues = [
        lin("CON-1", "In Progress", labels=["Blocked"]),
        lin("CON-2", "Blocked"),
    ]
    r = report(make_ws(tmp_path), capsys)
    assert ids(r["blocked"]) == ["CON-1", "CON-2"]
    assert r["in_progress"] == []


def test_linear_unmapped_state_is_backlog(tmp_path, env, capsys):
    env.open_issues = [
        lin("CON-1", "Icebox", "unstarted"),
        lin("CON-2", "Triage", "triage"),
        lin("CON-3", "In Review", "started"),
    ]
    r = report(make_ws(tmp_path), capsys)
    assert ids(r["backlog"]) == ["CON-1"]
    assert ids(r["triage"]) == ["CON-2"]
    assert ids(r["in_review"]) == ["CON-3"]


def test_archived_track_fills_track_id_but_no_drift(tmp_path, env, capsys):
    env.open_issues = [lin("CON-4")]
    env.prs = [pr(7, "feat: CON-4")]
    archive = {
        "old": (
            {"track_id": "old", "linear": "CON-4"},
            "- [ ] stale open task\n",
        ),
        "old2": ({"track_id": "old2"}, "- [ ] x\n"),
    }
    r = report(make_ws(tmp_path, archive=archive), capsys)
    assert r["in_progress"][0]["track_id"] == "old"
    assert r["in_progress_without_track"] == []
    # archived open tasks do not block a candidate
    assert ids(r["reconcile_candidates"]) == ["CON-4"]
    assert r["track_without_issue"] == [] and r["done_with_open_plan"] == []


def test_active_track_preferred_over_archive(tmp_path, env, capsys):
    env.open_issues = [lin("CON-4")]
    n, t = track("CON-4", "- [x] a\n")
    archive = {"old": ({"track_id": "old", "linear": "CON-4"}, "")}
    r = report(make_ws(tmp_path, tracks={n: t}, archive=archive), capsys)
    assert r["in_progress"][0]["track_id"] == n


def test_pr_url_is_most_recently_merged_non_init_match(tmp_path, env, capsys):
    env.open_issues = [lin("CON-12")]
    env.prs = [
        pr(1, "feat: CON-12 early", merged="2026-11-01T00:00:00Z"),
        pr(
            3,
            "chore(conductor): initialize track CON-12",
            merged="2026-12-04T00:00:00Z",
        ),
        pr(2, "fix: CON-12 later", merged="2026-11-20T00:00:00Z"),
    ]
    r = report(make_ws(tmp_path), capsys)
    assert r["reconcile_candidates"][0]["pr_url"].endswith("/pull/2")


def test_no_plan_md_means_no_open_tasks(tmp_path, env, capsys):
    env.open_issues = [lin("CON-12")]
    env.prs = [pr(7, "feat: CON-12")]
    ws = make_ws(
        tmp_path, tracks={"t": ({"track_id": "t", "linear": "CON-12"}, None)}
    )
    assert ids(report(ws, capsys)["reconcile_candidates"]) == ["CON-12"]


def test_closeout_requires_issue_id_and_word(tmp_path, env, capsys):
    env.open_issues = [lin("CON-12")]
    env.prs = [pr(7, "feat: CON-12")]
    # mentions a different id: not a close-out task, so it counts as open
    n, t = track("CON-12", "- [ ] Mark CON-123 Done\n")
    r = report(make_ws(tmp_path, tracks={n: t}), capsys)
    assert r["merged_but_active"][0]["why"] == "open_plan_tasks"


@pytest.mark.parametrize(
    "line", ["- [ ] Review CON-12\n", "- [ ] Mark CON-12 undone\n"]
)
def test_closeout_negative_cases(tmp_path, env, capsys, line):
    env.open_issues = [lin("CON-12")]
    env.prs = [pr(7, "feat: CON-12")]
    n, t = track("CON-12", line)
    r = report(make_ws(tmp_path, tracks={n: t}), capsys)
    assert r["merged_but_active"][0]["why"] == "open_plan_tasks"


def test_plain_ticked_and_indented_tasks():
    lines = ["- [x] a", "  - [ ] sub", "- [~] t", "* [ ] not a dash item"]
    assert cr.count_open_tasks("linear", "CON-1", lines) == 2


# ------------------------------------------------------------ GitHub


def test_github_backend_end_to_end(tmp_path, env, capsys):
    env.gh_issues = [
        {
            "number": 12,
            "title": "A",
            "url": "u12",
            "updatedAt": "2026-11-01T00:00:00Z",
            "labels": [{"name": "in-progress"}],
        },
        {
            "number": 13,
            "title": "B",
            "url": "u13",
            "updatedAt": "2026-12-04T00:00:00Z",
            "labels": [{"name": "blocked"}, {"name": "in-progress"}],
        },
        {
            "number": 14,
            "title": "C",
            "url": "u14",
            "updatedAt": "2026-12-04T00:00:00Z",
            "labels": [{"name": "in-review"}],
        },
        {
            "number": 15,
            "title": "D",
            "url": "u15",
            "updatedAt": "2026-12-04T00:00:00Z",
            "labels": [],
        },
    ]
    env.prs = [pr(30, "feat: x (#12)"), pr(31, "feat y", branch="14-slug")]
    env.gh_views["7"] = {
        "state": "CLOSED",
        "stateReason": "COMPLETED",
        "title": "T7",
        "url": "u7",
    }
    env.gh_views["8"] = {
        "state": "CLOSED",
        "stateReason": "NOT_PLANNED",
        "title": "T8",
        "url": "u8",
    }
    tracks = {
        "t7": ({"track_id": "t7", "github": "o/r#7"}, "- [ ] left\n"),
        "t8": ({"track_id": "t8", "github": "#8"}, "- [ ] left\n"),
        "t9": ({"track_id": "t9", "github": "9"}, "- [ ] x\n"),
        "t12": ({"track_id": "t12", "github": 12}, "- [x] a\n"),
    }
    r = report(make_ws(tmp_path, backend="github", tracks=tracks), capsys)
    assert r["backend"] == "github"
    assert r["triage"] == []
    assert ids(r["in_progress"]) == ["#12"]
    assert ids(r["blocked"]) == ["#13"]
    assert ids(r["in_review"]) == ["#14"]
    assert ids(r["backlog"]) == ["#15"]
    assert ids(r["stale_in_progress"]) == ["#12"]
    assert ids(r["done_with_open_plan"]) == ["#7"]
    assert r["track_without_issue"] == [{"track_id": "t9", "issue_id": "#9"}]
    cands = {c["id"]: c for c in r["reconcile_candidates"]}
    assert set(cands) == {"#12", "#14"}
    assert cands["#12"]["command"] == (
        "python3 scripts/github_cli.py transition 12 --state done "
        "--pr https://github.com/o/r/pull/30 --execute"
    )
    assert ids(r["in_progress_without_track"]) == ["#14"]
    assert env.gql_bodies == []
    for argv in env.gh_calls:
        assert argv[1:3] in (
            ["pr", "list"],
            ["issue", "list"],
            ["issue", "view"],
        )
    assert not any(
        c[3] in ("12",) for c in env.gh_calls if c[1:3] == ["issue", "view"]
    )


def test_github_gh_missing_exit_2(tmp_path, env, capsys):
    env.gh_missing = True
    code, out, err = run_main(make_ws(tmp_path, backend="github"), capsys)
    assert code == 2 and out == ""


def test_github_gh_unauthenticated_exit_2(tmp_path, env, capsys):
    env.gh_fail = True
    assert run_main(make_ws(tmp_path, backend="github"), capsys)[0] == 2


def test_github_pr_list_failure_exit_2(tmp_path, env, monkeypatch, capsys):
    real = env.run

    def run(argv, **kw):
        if argv[1:3] == ["pr", "list"]:
            return subprocess.CompletedProcess(argv, 1, "", "boom")
        return real(argv, **kw)

    monkeypatch.setattr(cr.subprocess, "run", run)
    assert run_main(make_ws(tmp_path, backend="github"), capsys)[0] == 2


def test_github_open_track_issue_is_not_drift(tmp_path, env, capsys):
    env.gh_views["7"] = {
        "state": "OPEN",
        "stateReason": "",
        "title": "T",
        "url": "u",
    }
    tracks = {"t7": ({"track_id": "t7", "github": "7"}, "- [ ] x\n")}
    r = report(make_ws(tmp_path, backend="github", tracks=tracks), capsys)
    assert r["done_with_open_plan"] == [] and r["track_without_issue"] == []


def test_github_gh_missing_during_lookup_exit_2(
    tmp_path, env, monkeypatch, capsys
):
    real = env.run

    def run(argv, **kw):
        if argv[1:3] == ["issue", "view"]:
            raise FileNotFoundError("gh")
        return real(argv, **kw)

    monkeypatch.setattr(cr.subprocess, "run", run)
    tracks = {"t7": ({"track_id": "t7", "github": "7"}, "")}
    assert (
        run_main(make_ws(tmp_path, backend="github", tracks=tracks), capsys)[0]
        == 2
    )


# --------------------------------------------------------------- transport


def test_graphql_errors_exit_1(tmp_path, env, monkeypatch, capsys):
    def urlopen(req, timeout=None):
        return _Resp(json.dumps({"errors": [{"message": "Bad request"}]}))

    monkeypatch.setattr(cr.urllib.request, "urlopen", urlopen)
    assert run_main(make_ws(tmp_path), capsys)[0] == 1


def test_graphql_retries_then_fails(tmp_path, env, monkeypatch, capsys):
    calls = []

    def urlopen(req, timeout=None):
        calls.append(1)
        raise urllib.error.URLError("down")

    monkeypatch.setattr(cr.urllib.request, "urlopen", urlopen)
    assert run_main(make_ws(tmp_path), capsys)[0] == 1
    assert len(calls) == cr._MAX_ATTEMPTS


def test_graphql_retries_5xx_then_succeeds(tmp_path, env, monkeypatch, capsys):
    state = {"n": 0}
    real = env.urlopen

    def urlopen(req, timeout=None):
        state["n"] += 1
        if state["n"] == 1:
            raise urllib.error.HTTPError("u", 503, "x", {}, None)
        return real(req, timeout)

    monkeypatch.setattr(cr.urllib.request, "urlopen", urlopen)
    assert report(make_ws(tmp_path), capsys)["backend"] == "linear"


def test_graphql_4xx_fails_immediately(tmp_path, env, monkeypatch, capsys):
    calls = []

    def urlopen(req, timeout=None):
        calls.append(1)
        raise urllib.error.HTTPError("u", 401, "x", {}, io.BytesIO(b"nope"))

    monkeypatch.setattr(cr.urllib.request, "urlopen", urlopen)
    code, _, err = run_main(make_ws(tmp_path), capsys)
    assert code == 1 and len(calls) == 1 and "401" in err


def test_linear_lookup_other_error_propagates(
    tmp_path, env, monkeypatch, capsys
):
    real = env.urlopen

    def urlopen(req, timeout=None):
        if "issue(id" in json.loads(req.data.decode())["query"]:
            return _Resp(json.dumps({"errors": [{"message": "rate limited"}]}))
        return real(req, timeout)

    monkeypatch.setattr(cr.urllib.request, "urlopen", urlopen)
    n, t = track("CON-5", "")
    assert run_main(make_ws(tmp_path, tracks={n: t}), capsys)[0] == 1


def test_linear_lookup_null_issue_is_not_found(
    tmp_path, env, monkeypatch, capsys
):
    real = env.urlopen

    def urlopen(req, timeout=None):
        if "issue(id" in json.loads(req.data.decode())["query"]:
            return _Resp(json.dumps({"data": {"issue": None}}))
        return real(req, timeout)

    monkeypatch.setattr(cr.urllib.request, "urlopen", urlopen)
    n, t = track("CON-5", "")
    r = report(make_ws(tmp_path, tracks={n: t}), capsys)
    assert r["track_without_issue"][0]["issue_id"] == "CON-5"


def test_gh_invalid_json_on_github_exit_1(tmp_path, env, monkeypatch, capsys):
    monkeypatch.setattr(
        cr.subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, "not json", ""),
    )
    code, out, err = run_main(make_ws(tmp_path, backend="github"), capsys)
    assert code == 1 and out == "" and err.startswith("error:")


def test_track_with_bad_metadata_json_is_without_issue(tmp_path, env, capsys):
    ws = make_ws(tmp_path)
    d = ws / "conductor" / "tracks" / "broken"
    d.mkdir(parents=True)
    (d / "metadata.json").write_text("{not json")
    r = report(ws, capsys)
    assert r["track_without_issue"] == [
        {"track_id": "broken", "issue_id": None}
    ]


def test_unparseable_updated_at_is_not_stale(tmp_path, env, capsys):
    env.open_issues = [
        lin("CON-1", updated="garbage"),
        lin("CON-2", updated="2020-01-01T00:00:00"),
    ]
    r = report(make_ws(tmp_path), capsys)
    assert ids(r["stale_in_progress"]) == ["CON-2"]


def test_output_has_all_keys(tmp_path, env, capsys):
    r = report(make_ws(tmp_path), capsys)
    assert set(r) == {
        "backend",
        "done_policy",
        "truncated",
        "prs_available",
        "triage",
        "backlog",
        "in_progress",
        "in_review",
        "blocked",
        "reconcile_candidates",
        "merged_but_active",
        "done_with_open_plan",
        "finished_track_not_archived",
        "stale_in_progress",
        "in_progress_without_track",
        "epics_without_track",
        "track_without_issue",
    }
    assert r["prs_available"] is True and r["truncated"] is False


# ------------------------------------------------- unreadable workspace files


def _bad_track(ws, name, data):
    d = ws / "conductor" / "tracks" / name
    d.mkdir(parents=True)
    (d / "metadata.json").write_bytes(data)
    return d


def test_invalid_utf8_metadata_is_without_issue(tmp_path, env, capsys):
    ws = make_ws(tmp_path)
    _bad_track(ws, "bad", b"\xff\xfe\x00bad")
    r = report(ws, capsys)
    assert r["track_without_issue"] == [{"track_id": "bad", "issue_id": None}]


def test_metadata_not_an_object_is_without_issue(tmp_path, env, capsys):
    ws = make_ws(tmp_path)
    _bad_track(ws, "lst", b"[1, 2]")
    r = report(ws, capsys)
    assert r["track_without_issue"] == [{"track_id": "lst", "issue_id": None}]


def test_invalid_utf8_plan_means_no_open_tasks(tmp_path, env, capsys):
    env.open_issues = [lin("CON-12")]
    env.prs = [pr(7, "feat: CON-12")]
    ws = make_ws(tmp_path)
    d = _bad_track(ws, "t", b'{"track_id": "t", "linear": "CON-12"}')
    (d / "plan.md").write_bytes(b"\xff\xfe- [ ]")
    assert ids(report(ws, capsys)["reconcile_candidates"]) == ["CON-12"]


def test_unreadable_plan_md_is_tolerated(tmp_path, env, capsys):
    ws = make_ws(tmp_path)
    d = _bad_track(ws, "t", b'{"track_id": "t", "linear": "CON-12"}')
    (d / "plan.md").mkdir()  # reading a directory raises OSError
    env.open_issues = [lin("CON-12")]
    assert report(ws, capsys)["backend"] == "linear"


def test_invalid_utf8_tracker_file_exit_1(tmp_path, env, capsys):
    ws = make_ws(tmp_path)
    (ws / "conductor" / "linear.md").write_bytes(b"\xff\xfe\x00")
    code, out, err = run_main(ws, capsys)
    assert code == 1 and out == "" and "cannot read" in err
    assert "Traceback" not in err


def test_unreadable_tracker_file_exit_1(tmp_path, env, monkeypatch, capsys):
    ws = make_ws(tmp_path)
    real = Path.read_text

    def read_text(self, *args, **kwargs):
        if self.name == "linear.md":
            raise PermissionError("denied")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    code, out, err = run_main(ws, capsys)
    assert code == 1 and "cannot read linear.md" in err


# ------------------------------------------------ review fix round 1 (CON-18)


def test_r1_blocked_label_in_progress_only_in_blocked(tmp_path, env, capsys):
    env.open_issues = [
        lin(
            "CON-1",
            "In Progress",
            updated="2026-01-01T00:00:00Z",
            labels=["Blocked"],
        ),
        lin("CON-2", "In Review", labels=["blocked"]),
    ]
    r = report(make_ws(tmp_path), capsys)
    assert ids(r["blocked"]) == ["CON-1", "CON-2"]
    assert r["in_progress"] == [] and r["in_review"] == []
    assert r["stale_in_progress"] == []
    assert r["in_progress_without_track"] == []


def test_r3_github_lookup_not_found_vs_other_failure(tmp_path, env, capsys):
    tracks = {"t9": ({"track_id": "t9", "github": "9"}, "- [ ] x\n")}
    ws = make_ws(tmp_path, backend="github", tracks=tracks)
    r = report(ws, capsys)  # real not-found stderr
    assert r["track_without_issue"] == [{"track_id": "t9", "issue_id": "#9"}]


def test_r3_github_lookup_other_failure_exit_2(
    tmp_path, env, monkeypatch, capsys
):
    real = env.run

    def run(argv, **kwargs):
        if argv[1:3] == ["issue", "view"]:
            return subprocess.CompletedProcess(argv, 1, "", "network down")
        return real(argv, **kwargs)

    monkeypatch.setattr(cr.subprocess, "run", run)
    tracks = {"t9": ({"track_id": "t9", "github": "9"}, "")}
    ws = make_ws(tmp_path, backend="github", tracks=tracks)
    code, out, err = run_main(ws, capsys)
    assert code == 2 and out == "" and "network down" in err


@pytest.mark.parametrize(
    "extra",
    [
        ["--limit", "0"],
        ["--limit", "-3"],
        ["--stale-days", "-1"],
        ["--limit", "abc"],
        ["--bogus"],
    ],
)
def test_r4_argument_errors_exit_1(tmp_path, env, capsys, extra):
    ws = make_ws(tmp_path)
    code, out, err = run_main(ws, capsys, *extra)
    assert code == 1 and out == "" and "error" in err
    assert env.gql_bodies == [] and env.gh_calls == []


def test_r4_missing_workspace_exit_1(env, capsys):
    assert cr.main([]) == 1
    assert "workspace" in capsys.readouterr().err


def test_r4_boundary_values_accepted(tmp_path, env, capsys):
    ws = make_ws(tmp_path)
    r = report(ws, capsys, "--limit", "1", "--stale-days", "0")
    assert r["backend"] == "linear"


def test_r5_retries_timeout_and_oserror(tmp_path, env, monkeypatch, capsys):
    real = env.urlopen
    errors = [TimeoutError("slow"), ConnectionResetError("reset")]

    def urlopen(req, timeout=None):
        if errors:
            raise errors.pop(0)
        return real(req, timeout)

    monkeypatch.setattr(cr.urllib.request, "urlopen", urlopen)
    assert report(make_ws(tmp_path), capsys)["backend"] == "linear"


def test_r5_timeout_exhausted_exit_1(tmp_path, env, monkeypatch, capsys):
    def urlopen(req, timeout=None):
        raise TimeoutError("slow")

    monkeypatch.setattr(cr.urllib.request, "urlopen", urlopen)
    code, out, err = run_main(make_ws(tmp_path), capsys)
    assert code == 1 and err.startswith("error:") and "slow" in err


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        json.dumps({"nodata": 1}),
        json.dumps({"data": None}),
        json.dumps({"data": {}}),
        json.dumps({"data": {"issues": {}}}),
        json.dumps({"data": {"issues": {"nodes": [{"title": "x"}]}}}),
        json.dumps([1]),
    ],
)
def test_r5_malformed_response_exit_1(tmp_path, env, monkeypatch, capsys, text):
    monkeypatch.setattr(
        cr.urllib.request, "urlopen", lambda req, timeout=None: _Resp(text)
    )
    code, out, err = run_main(make_ws(tmp_path), capsys)
    assert code == 1 and out == "" and err.startswith("error:")
    assert "Traceback" not in err


def test_r5_malformed_lookup_response_exit_1(
    tmp_path, env, monkeypatch, capsys
):
    real = env.urlopen

    def urlopen(req, timeout=None):
        if "issue(id" in json.loads(req.data.decode())["query"]:
            return _Resp(json.dumps({"data": {"issue": {"state": 3}}}))
        return real(req, timeout)

    monkeypatch.setattr(cr.urllib.request, "urlopen", urlopen)
    n, t = track("CON-5", "")
    code, out, err = run_main(make_ws(tmp_path, tracks={n: t}), capsys)
    assert code == 1 and err.startswith("error:")


def test_r5_malformed_github_json_shape_exit_1(tmp_path, env, capsys):
    env.gh_issues = [{"title": "no number"}]
    code, out, err = run_main(make_ws(tmp_path, backend="github"), capsys)
    assert code == 1 and err.startswith("error:")


# ------------------------------------------------ review fix round 2 (CON-18)


def test_r2_non_utf8_body_exit_1(tmp_path, env, monkeypatch, capsys):
    class Bad(_Resp):
        def read(self) -> bytes:
            return b"\xff\xfe{"

    monkeypatch.setattr(
        cr.urllib.request, "urlopen", lambda req, timeout=None: Bad("")
    )
    code, out, err = run_main(make_ws(tmp_path), capsys)
    assert code == 1 and out == "" and err.startswith("error:")
    assert "Traceback" not in err


def test_r2_incomplete_read_is_retried_then_exit_1(
    tmp_path, env, monkeypatch, capsys
):
    calls = []

    def urlopen(req, timeout=None):
        calls.append(1)
        raise http.client.IncompleteRead(b"abc", 10)

    monkeypatch.setattr(cr.urllib.request, "urlopen", urlopen)
    code, out, err = run_main(make_ws(tmp_path), capsys)
    assert code == 1 and err.startswith("error:") and "Traceback" not in err
    assert len(calls) == cr._MAX_ATTEMPTS


def test_r2_incomplete_read_then_success(tmp_path, env, monkeypatch, capsys):
    real = env.urlopen
    errors = [http.client.IncompleteRead(b"a", 5)]

    def urlopen(req, timeout=None):
        if errors:
            raise errors.pop()
        return real(req, timeout)

    monkeypatch.setattr(cr.urllib.request, "urlopen", urlopen)
    assert report(make_ws(tmp_path), capsys)["backend"] == "linear"


def test_r2_github_pr_list_malformed_json_exit_1(
    tmp_path, env, monkeypatch, capsys
):
    real = env.run

    def run(argv, **kw):
        if argv[1:3] == ["pr", "list"]:
            return subprocess.CompletedProcess(argv, 0, "{bad", "")
        return real(argv, **kw)

    monkeypatch.setattr(cr.subprocess, "run", run)
    code, out, err = run_main(make_ws(tmp_path, backend="github"), capsys)
    assert code == 1 and err.startswith("error:")


def test_r3_non_object_lookup_response_exit_1(
    tmp_path, env, monkeypatch, capsys
):
    real = env.run

    def run(argv, **kw):
        if argv[1:3] == ["issue", "view"]:
            return subprocess.CompletedProcess(argv, 0, "[1]", "")
        return real(argv, **kw)

    monkeypatch.setattr(cr.subprocess, "run", run)
    tracks = {"t9": ({"track_id": "t9", "github": "9"}, "")}
    ws = make_ws(tmp_path, backend="github", tracks=tracks)
    code, out, err = run_main(ws, capsys)
    assert code == 1 and out == ""
    assert "gh issue view: unexpected output" in err


def test_r4_non_integer_argument_chains_cause():
    convert = cr._int_at_least(1)
    with pytest.raises(cr.argparse.ArgumentTypeError) as info:
        convert("abc")
    assert isinstance(info.value.__cause__, ValueError)


# ------------------------------------------------------ seam review (CON-9)


def _bad_pr_list(env, monkeypatch, text):
    real = env.run

    def run(argv, **kwargs):
        if argv[1:3] == ["pr", "list"]:
            return subprocess.CompletedProcess(argv, 0, text, "")
        return real(argv, **kwargs)

    monkeypatch.setattr(cr.subprocess, "run", run)


@pytest.mark.parametrize("text", ['{"a": 1}', "[1]", '"x"'])
def test_s7_bad_pr_list_shape_github_exit_1(
    tmp_path, env, monkeypatch, capsys, text
):
    _bad_pr_list(env, monkeypatch, text)
    code, out, err = run_main(make_ws(tmp_path, backend="github"), capsys)
    assert code == 1 and out == "" and err.startswith("error:")
    assert "Traceback" not in err


@pytest.mark.parametrize("text", ['{"a": 1}', "[1]", '"x"'])
def test_s7_bad_pr_list_shape_linear_not_available(
    tmp_path, env, monkeypatch, capsys, text
):
    _bad_pr_list(env, monkeypatch, text)
    env.open_issues = [lin("CON-12")]
    r = report(make_ws(tmp_path), capsys)
    assert r["prs_available"] is False
    assert r["reconcile_candidates"] == [] and r["merged_but_active"] == []


# --------------------------------------------------------------- CON-31 drift


def test_con31_done_and_canceled_tracks_in_active_are_unarchived(
    tmp_path, env, capsys
):
    env.open_issues = [lin("CON-3", "In Progress")]
    env.lookups["CON-5"] = lin("CON-5", "Done", "completed")
    env.lookups["CON-6"] = lin("CON-6", "Canceled", "canceled")
    env.lookups["CON-7"] = lin("CON-7", "Done", "completed")
    tracks = {
        "dir-con-3": ({"track_id": "t-con-3", "linear": "CON-3"}, "- [ ] x\n"),
        "dir-con-5": ({"track_id": "t-con-5", "linear": "CON-5"}, "- [x] a\n"),
        "dir-con-6": (
            {"track_id": "t-con-6", "linear": "CON-6"},
            "- [ ] open\n",
        ),
    }
    archive = {
        "dir-con-7": ({"track_id": "t-con-7", "linear": "CON-7"}, "- [x] a\n")
    }
    r = report(make_ws(tmp_path, tracks=tracks, archive=archive), capsys)
    by_id = {item["id"]: item for item in r["finished_track_not_archived"]}
    assert set(by_id) == {"CON-5", "CON-6"}
    assert by_id["CON-5"] == {
        "id": "CON-5",
        "title": "Title CON-5",
        "url": "https://linear.app/x/issue/CON-5",
        "track_id": "t-con-5",
        "state": "done",
        "command": (
            "git mv conductor/tracks/dir-con-5 conductor/archive/dir-con-5"
        ),
    }
    assert by_id["CON-6"]["state"] == "obsolete"
    assert (
        by_id["CON-6"]["command"]
        == "git mv conductor/tracks/dir-con-6 conductor/archive/dir-con-6"
    )
    assert r["done_with_open_plan"] == []


def test_con31_done_with_open_plan_appears_in_both_lists(tmp_path, env, capsys):
    env.lookups["CON-5"] = lin("CON-5", "Done", "completed")
    tracks = {
        "dir-con-5": (
            {"track_id": "t-con-5", "linear": "CON-5"},
            "- [x] a\n- [ ] left\n",
        )
    }
    r = report(make_ws(tmp_path, tracks=tracks), capsys)
    assert ids(r["done_with_open_plan"]) == ["CON-5"]
    assert ids(r["finished_track_not_archived"]) == ["CON-5"]


def test_con31_github_closed_tracks_unarchived(tmp_path, env, capsys):
    env.gh_views["7"] = {
        "state": "CLOSED",
        "stateReason": "COMPLETED",
        "title": "T7",
        "url": "u7",
    }
    env.gh_views["8"] = {
        "state": "CLOSED",
        "stateReason": "NOT_PLANNED",
        "title": "T8",
        "url": "u8",
    }
    tracks = {
        "dir-7": ({"track_id": "t7", "github": "#7"}, "- [x] a\n"),
        "dir-8": ({"track_id": "t8", "github": "#8"}, "- [ ] left\n"),
    }
    r = report(make_ws(tmp_path, backend="github", tracks=tracks), capsys)
    by_id = {item["id"]: item for item in r["finished_track_not_archived"]}
    assert set(by_id) == {"#7", "#8"}
    assert by_id["#7"]["state"] == "done"
    assert (
        by_id["#7"]["command"]
        == "git mv conductor/tracks/dir-7 conductor/archive/dir-7"
    )
    assert by_id["#8"]["state"] == "obsolete"
    assert r["done_with_open_plan"] == []


def test_con31_epics_without_track_linear(tmp_path, env, capsys):
    env.open_issues = [
        lin("CON-10", "In Progress", children=["c1"]),
        lin("CON-11", "In Progress", children=["c2"]),
        lin("CON-12", "Backlog", "unstarted", children=["c3"]),
        lin("CON-13", "In Review", "started", children=["c4"]),
        lin("CON-14", "In Progress", labels=["Blocked"], children=["c5"]),
        lin("CON-15", "In Progress", children=[]),
        lin("CON-16", "In Progress"),
    ]
    tracks = {
        "epic-11": ({"track_id": "epic-11", "linear": "CON-11"}, "- [ ] a\n"),
        # Mentioning (CON-10) in another track's heading is NOT an epic track.
        "sub-work": (
            {"track_id": "sub-work", "linear": "CON-16"},
            "## Phase 1 (CON-10)\n- [ ] sub\n",
        ),
    }
    r = report(make_ws(tmp_path, tracks=tracks), capsys)
    assert ids(r["epics_without_track"]) == ["CON-10"]
    assert r["epics_without_track"][0]["track_id"] == "sub-work"
    # CON-10 has track_id="sub-work" via heading_scopes, so it is absent from
    # in_progress_without_track yet STILL flagged by epics_without_track.
    # Non-epic CON-15 is in in_progress_without_track, not epics_without_track.
    assert ids(r["in_progress_without_track"]) == ["CON-13", "CON-15"]


def test_con31_epics_without_track_github_and_query_shape(
    tmp_path, env, capsys
):
    env.gh_issues = [
        {
            "number": 20,
            "title": "Epic A",
            "url": "u20",
            "updatedAt": "2026-12-04T00:00:00Z",
            "labels": [{"name": "in-progress"}],
            "subIssues": [{"number": 21}],
        },
        {
            "number": 22,
            "title": "Epic B",
            "url": "u22",
            "updatedAt": "2026-12-04T00:00:00Z",
            "labels": [{"name": "in-progress"}],
            "subIssuesSummary": {"total": 2},
        },
        {
            "number": 23,
            "title": "Non-epic",
            "url": "u23",
            "updatedAt": "2026-12-04T00:00:00Z",
            "labels": [{"name": "in-progress"}],
        },
    ]
    tracks = {"t22": ({"track_id": "t22", "github": "22"}, "- [ ] x\n")}
    r = report(make_ws(tmp_path, backend="github", tracks=tracks), capsys)
    assert ids(r["epics_without_track"]) == ["#20"]
    issue_list_call = next(
        c for c in env.gh_calls if c[1:3] == ["issue", "list"]
    )
    json_fields = issue_list_call[issue_list_call.index("--json") + 1]
    assert json_fields == "number,title,url,labels,updatedAt"


def test_con31_linear_query_complexity_and_readonly(tmp_path, env, capsys):
    env.open_issues = [lin("CON-10", "In Progress", children=["c1"])]
    env.lookups["CON-5"] = lin("CON-5", "Done", "completed")
    n, t = track("CON-5", "- [x] a\n")
    ws = make_ws(tmp_path, tracks={n: t})
    before = sorted(str(p) for p in ws.rglob("*"))
    contents = {p: p.read_text() for p in ws.rglob("*") if p.is_file()}

    r = report(ws, capsys)
    assert ids(r["finished_track_not_archived"]) == ["CON-5"]
    assert ids(r["epics_without_track"]) == ["CON-10"]

    issues_query = json.loads(env.gql_bodies[0])["query"]
    lookup_query = json.loads(env.gql_bodies[1])["query"]
    assert "children(first: 1) { nodes { id } }" in issues_query
    assert "children" not in lookup_query
    assert all("mutation" not in b for b in env.gql_bodies)
    assert sorted(str(p) for p in ws.rglob("*")) == before
    assert {p: p.read_text() for p in ws.rglob("*") if p.is_file()} == contents
